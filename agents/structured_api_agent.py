import json
import pandas as pd
import sqlite3
import os
import sys

def build_punjab_agri_db(db_name="punjab_agricultural_data.db"):
    # 1. Resolve paths
    # The script lives in the 'agent' folder. We need to save the DB in the 'db' folder.
    current_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(current_dir)
    db_folder = os.path.join(parent_dir, 'db')
    
    # Ensure the db directory exists
    os.makedirs(db_folder, exist_ok=True)
    db_path = os.path.join(db_folder, db_name)
    
    print(f"Target Database Path: {db_path}")

    def clean_and_standardize_table(df, state_code_col, dist_name_col):
        """Standardizes ID columns, filters for Punjab, and coerces metrics to numeric."""
        rename_map = {
            state_code_col: 'state_code',
            'STNAME': 'state_name',
            'DIST': 'district_code',
            dist_name_col: 'district_name',
            'YEAR': 'year'
        }
        df = df.rename(columns=rename_map)
        df = df[df['state_name'].str.strip().str.title() == 'Punjab'].copy()
        df = df.replace('.', pd.NA)
        df = df.loc[:, ~df.columns.astype(str).str.contains('^Unnamed')]
        
        id_cols = ['state_code', 'state_name', 'district_code', 'district_name', 'year']
        for col in df.columns:
            if col not in id_cols:
                # Coerce to numeric, ignoring errors (keeps strings as strings if they fail)
                df[col] = pd.to_numeric(df[col], errors='ignore')
                
        return df

    # We assume the source files are available in the current working directory where the script is executed
    
    # ---------------------------------------------------------
    # 1. Read and Clean Excel Files
    # ---------------------------------------------------------
    print("Processing Area Production...")
    df_area = pd.read_excel("data/area-production.xlsx", sheet_name='all crops-season wise', header=9)
    df_area = clean_and_standardize_table(df_area, state_code_col='State Code', dist_name_col='DISTNAME')

    print("Processing Groundwater...")
    df_gw = pd.read_excel("data/groundwater.xlsx", sheet_name='ground-water', header=8)
    df_gw = clean_and_standardize_table(df_gw, state_code_col='STCODE', dist_name_col='DTNAME')

    print("Processing Warehouse...")
    df_wh = pd.read_excel("data/warehouse.xlsx", sheet_name='Warehouse', header=9)
    df_wh = clean_and_standardize_table(df_wh, state_code_col='STCODE', dist_name_col='DTNAME')

    # ---------------------------------------------------------
    # 2. Read and Clean JSON File (soilType.txt)
    # ---------------------------------------------------------
    print("Processing Soil Type...")
    with open("data/soilType.txt", "r", encoding="utf-8") as f:
        soil_json = json.load(f)
    
    # Extract headers and data
    headers = [h["header"] for h in soil_json["headers"]]
    df_soil_raw = pd.DataFrame(soil_json["data"], columns=headers)
    
    # Standardize names to match the Excel datasets
    rename_map_soil = {
        'State Code': 'state_code',
        'State Name': 'state_name',
        'Dist Code': 'district_code',
        'Dist Name': 'district_name',
        'Year': 'year'
    }
    df_soil = df_soil_raw.rename(columns=rename_map_soil)
    
    # Filter for Punjab
    df_soil = df_soil[df_soil['state_name'].str.strip().str.title() == 'Punjab'].copy()
    
    # ---------------------------------------------------------
    # 3. Store in SQLite Database
    # ---------------------------------------------------------
    print(f"Connecting to SQLite database at '{db_path}'...")
    with sqlite3.connect(db_path) as conn:
        df_area.to_sql('area_production', conn, if_exists='replace', index=False)
        df_gw.to_sql('groundwater', conn, if_exists='replace', index=False)
        df_wh.to_sql('warehouse', conn, if_exists='replace', index=False)
        df_soil.to_sql('soil_type', conn, if_exists='replace', index=False)
        
    print("\n--- Database Build Complete ---")
    print(f"Table 'area_production': {len(df_area)} rows")
    print(f"Table 'groundwater':     {len(df_gw)} rows")
    print(f"Table 'warehouse':       {len(df_wh)} rows")
    print(f"Table 'soil_type':       {len(df_soil)} rows")
    print("All primary key columns standardized to: state_code, state_name, district_code, district_name, year")

if __name__ == "__main__":
    build_punjab_agri_db()