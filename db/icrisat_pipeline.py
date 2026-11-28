import os
import json
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import urllib3
import sqlite3
import pandas as pd
import re
import logging
import argparse
from typing import List, Dict, Any

# Disable strict SSL warnings (crucial for older institutional servers)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# List of Punjab districts
PUNJAB_DISTRICT_CODES = [166, 167, 168, 169]

def clean_sql_name(name: str) -> str:
    """Replaces spaces and special characters with underscores for SQL compatibility."""
    return re.sub(r'\W+', '_', str(name).strip()).strip('_').lower()

def _get_robust_session() -> requests.Session:
    """Returns a requests Session with full browser emulation and retry logic."""
    session = requests.Session()
    
    # Aggressive retry strategy for connection drops
    retries = Retry(
        total=5, 
        backoff_factor=2, 
        status_forcelist=[403, 429, 500, 502, 503, 504],
        allowed_methods=["GET"]
    )
    session.mount('https://', HTTPAdapter(max_retries=retries))
    session.mount('http://', HTTPAdapter(max_retries=retries))
    
    # Full browser emulation to bypass Web Application Firewalls (WAF)
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1'
    })
    return session

def generate_crop_map(json_filepath: str) -> Dict[str, int]:
    """Fetches the ICRISAT schema, extracts all unique crops dynamically, and saves them as JSON."""
    logger.info(f"Generating dynamic crop mapping to {json_filepath}...")
    session = _get_robust_session()
    
    # Try HTTPS first, we can fallback to HTTP if needed
    api_endpoint = "https://data.icrisat.org/dldAPI/unapportioned/district/"
    
    try:
        # Added verify=False to bypass SSL handshake blocks
        response = session.get(api_endpoint, params={'district-code': 166}, timeout=45, verify=False)
        response.raise_for_status()
        json_data = response.json()
        
        crop_set = set()
        for dataset in json_data.get('subCategoryDataList', []):
            if dataset.get('datasetName') == "Area production yield":
                for h in dataset.get('headers', []):
                    header_name = h.get('header', '')
                    if header_name and header_name != "Year":
                        clean_crop = header_name.replace(" AREA", "").replace(" PRODUCTION", "").replace(" YIELD", "")
                        clean_crop = clean_crop.replace(" ", "_").lower().strip()
                        if clean_crop:
                            crop_set.add(clean_crop)
                break
                
        # Assign IDs to unique crops
        crop_map = {crop: idx for idx, crop in enumerate(sorted(list(crop_set)), start=1)}
        
        with open(json_filepath, 'w', encoding='utf-8') as f:
            json.dump(crop_map, f, indent=4)
            
        logger.info(f"Successfully mapped {len(crop_map)} crops.")
        return crop_map
        
    except Exception as e:
        logger.error(f"Failed to generate crop map: {str(e)}")
        raise

def fetch_and_store_unapportioned_dld(
    all_districts: bool = False,
    districts_list: List[int] = None,
    db_filename: str = 'icrisat_dld.db'
) -> Dict[str, Any]:
    
    # 1. Path Resolution
    db_dir = os.path.dirname(os.path.abspath(__file__))
    db_file_path = os.path.join(db_dir, db_filename)
    crop_map_path = os.path.join(db_dir, 'crop_map.json')
    
    logger.info(f"Database path set to: {db_file_path}")

    # 2. Dynamic Crop Map Resolution
    if not os.path.exists(crop_map_path):
        logger.warning("Crop map JSON not found. Triggering generation script...")
        try:
            crop_map = generate_crop_map(crop_map_path)
        except Exception as e:
            return {"status": "error", "message": f"Failed to generate crop map: {str(e)}"}
    else:
        try:
            with open(crop_map_path, 'r', encoding='utf-8') as f:
                crop_map = json.load(f)
                logger.info(f"Loaded existing crop map with {len(crop_map)} crops.")
        except Exception as e:
            return {"status": "error", "message": f"Failed to read crop map JSON: {str(e)}"}

    # 3. Resolve Districts
    target_districts = PUNJAB_DISTRICT_CODES if all_districts else (districts_list or [])
    if not target_districts:
        return {"status": "error", "message": "No districts resolved."}

    # 4. Fetch and Store Data
    session = _get_robust_session()
    api_endpoint = "https://data.icrisat.org/dldAPI/unapportioned/district/" 
    total_rows_inserted = 0
    tables_affected = set()

    try:
        conn = sqlite3.connect(db_file_path)
        
        for dist_code in target_districts:
            logger.info(f"Fetching bulk data for District {dist_code}...")
            # Added verify=False to bypass SSL handshake blocks
            response = session.get(api_endpoint, params={'district-code': dist_code}, timeout=60, verify=False)
            response.raise_for_status()
            json_data = response.json()
            
            # Metadata
            dist_info = json_data.get('districtInformation', {})
            if dist_info:
                df_dist = pd.DataFrame([dist_info])
                df_dist.columns = [clean_sql_name(col) for col in df_dist.columns]
                df_dist.to_sql('district_information', conn, if_exists='append', index=False)
                tables_affected.add('district_information')
            
            # Datasets
            for dataset in json_data.get('subCategoryDataList', []):
                table_name = clean_sql_name(dataset.get('datasetName', 'unknown_dataset'))
                cols = [clean_sql_name(h.get('header', 'col')) for h in dataset.get('headers', [])]
                raw_data = dataset.get('data', [])
                
                if not raw_data:
                    continue
                    
                df = pd.DataFrame(raw_data, columns=cols)
                df['dist_code'] = dist_code 
                
                for col in df.columns:
                    if col not in ['dist_code', 'year', 'state_code', 'soil_type_percent', 'length_of_growing_period_days']:
                        df[col] = pd.to_numeric(df[col], errors='coerce')
                        df.loc[df[col] == -1.0, col] = None
                        
                df.to_sql(table_name, conn, if_exists='append', index=False)
                tables_affected.add(table_name)
                total_rows_inserted += len(df)

        conn.commit()
        conn.close()
        
        return {
            "status": "success",
            "db_file_path": db_file_path,
            "districts_processed": target_districts,
            "tables_created": list(tables_affected),
            "total_rows_inserted": total_rows_inserted,
            "crops_mapped": len(crop_map)
        }

    except Exception as e:
        logger.error(f"Execution failed: {str(e)}")
        if 'conn' in locals():
            conn.close()
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch and store ICRISAT data for Punjab districts.")
    parser.add_argument("--all-districts", action="store_true", help="Fetch data for all predefined Punjab districts")
    parser.add_argument("--districts", type=int, nargs="+", help="Specific district codes to fetch (e.g., 166 167)")
    parser.add_argument("--db-filename", type=str, default="icrisat_dld.db", help="Name of the SQLite database file")
    
    args = parser.parse_args()
    
    if not args.all_districts and not args.districts:
        logger.info("No districts specified. Defaulting to all Punjab districts.")
        args.all_districts = True
        
    result = fetch_and_store_unapportioned_dld(
        all_districts=args.all_districts,
        districts_list=args.districts,
        db_filename=args.db_filename
    )
    
    print("\n--- Execution Summary ---")
    print(json.dumps(result, indent=4))