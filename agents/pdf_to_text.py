from pathlib import Path
import re
import time

import pymupdf
from translation_model import GurmukhiTranslator


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

GURMUKHI_PATTERN = re.compile(r"[\u0A00-\u0A7F]")

TABLE_START_PATTERN = re.compile(
    r"ਪੈਰਾਮੀਟਰ|ਮਾਪਦੰਡ"
)

TABLE_END_PATTERN = re.compile(
    r"ਪੂਰਵਾਨੁਮਾਨ ਸੰਖੇਪ|"
    r"ਪੂਰਵ ਅਨੁਮਾਨ ਸੰਖੇਪ|"
    r"ਮੌਸਮ ਦੀ ਸਲਾਹ|"
    r"ਖੇਤੀਬਾੜੀ ਸਲਾਹ|"
    r"ਪੂਰਵ ਅਨੁਮਾਨ"
)

# Maximum characters sent in one text segment.
MAX_CHUNK_LENGTH = 700

# Number of segments translated in one model call.
# Start with 4 on a CPU laptop with 8 GB RAM.
BATCH_SIZE = 4


# ---------------------------------------------------------
# TEXT HELPERS
# ---------------------------------------------------------

def contains_gurmukhi(text):
    return bool(GURMUKHI_PATTERN.search(text))


def is_number_or_date(text):
    text = text.strip()

    if not text:
        return True

    return bool(
        re.fullmatch(
            r"[\d\s.,:/()%+\-–—°℃℉*]+",
            text,
        )
    )


def split_into_chunks(text, max_chars=MAX_CHUNK_LENGTH):
    """
    Split text at sentence boundaries when possible.
    Long sentences are split without discarding characters.
    """
    text = re.sub(r"[ \t]+", " ", text).strip()

    if not text:
        return []

    sentences = re.split(r"(?<=[।.!?])\s+", text)

    chunks = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()

        if not sentence:
            continue

        if not current:
            current = sentence

        elif len(current) + len(sentence) + 1 <= max_chars:
            current += " " + sentence

        else:
            chunks.append(current)
            current = sentence

        while len(current) > max_chars:
            chunks.append(current[:max_chars])
            current = current[max_chars:]

    if current:
        chunks.append(current)

    return chunks


# ---------------------------------------------------------
# PDF EXTRACTION
# ---------------------------------------------------------

def extract_pdf_pages(pdf_path):
    """Extract text from every page, regardless of page count."""
    pages = []

    with pymupdf.open(pdf_path) as document:
        total_pages = len(document)
        print(f"PDF contains {total_pages} page(s).")

        for page_number, page in enumerate(document, start=1):
            text = page.get_text("text", sort=True).strip()
            pages.append((page_number, text))

    return pages


# ---------------------------------------------------------
# BATCH TRANSLATION
# ---------------------------------------------------------

def translate_segments(segments, translator):
    """
    Translate a list of text segments in batches.

    English-only segments are preserved. Original ordering is retained.
    """
    results = list(segments)
    pending_indices = []
    pending_texts = []

    for index, text in enumerate(segments):
        if text and contains_gurmukhi(text):
            pending_indices.append(index)
            pending_texts.append(text)

    if not pending_texts:
        return results

    translations = translator.translate_batch(pending_texts)

    for index, translation in zip(pending_indices, translations):
        results[index] = translation

    return results


def translate_paragraphs(text, translator):
    """
    Join wrapped PDF lines into paragraphs and translate the paragraphs
    in batches instead of making a separate model call for each one.
    """
    paragraphs = []
    current_lines = []

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if not line:
            if current_lines:
                paragraphs.append(" ".join(current_lines))
                current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        paragraphs.append(" ".join(current_lines))

    # Keep the paragraph structure while batching its chunks.
    paragraph_chunks = []
    chunk_locations = []

    for paragraph_index, paragraph in enumerate(paragraphs):
        if not contains_gurmukhi(paragraph):
            continue

        chunks = split_into_chunks(paragraph)

        for chunk_index, chunk in enumerate(chunks):
            paragraph_chunks.append(chunk)
            chunk_locations.append(
                (paragraph_index, chunk_index)
            )

    translations = translate_segments(
        paragraph_chunks,
        translator,
    )

    assembled = [[] for _ in paragraphs]

    for (paragraph_index, chunk_index), translation in zip(
        chunk_locations,
        translations,
    ):
        assembled[paragraph_index].append(translation)

    output_paragraphs = []

    for index, paragraph in enumerate(paragraphs):
        if not contains_gurmukhi(paragraph):
            output_paragraphs.append(paragraph)
        else:
            translated_chunks = assembled[index]
            output_paragraphs.append(
                "\n".join(translated_chunks)
                if translated_chunks
                else paragraph
            )

    return "\n\n".join(output_paragraphs)


# ---------------------------------------------------------
# WEATHER TABLE
# ---------------------------------------------------------

def process_weather_table(table_lines, translator):
    """
    Preserve the extracted weather table.

    Lines containing both Punjabi and numeric values are kept unchanged
    because translating the whole line could corrupt forecast values.
    Standalone Punjabi labels are translated in batches.
    """
    results = list(table_lines)
    pending_indices = []
    pending_texts = []

    for index, raw_line in enumerate(table_lines):
        line = raw_line.strip()

        if not line:
            results[index] = ""
            continue

        # Preserve all mixed-content rows, dates, and measurements.
        if re.search(r"\d", line):
            results[index] = line
            continue

        if contains_gurmukhi(line):
            pending_indices.append(index)
            pending_texts.append(line)
        else:
            results[index] = line

    translations = translate_segments(
        pending_texts,
        translator,
    )

    for index, translation in zip(pending_indices, translations):
        results[index] = translation

    return results


def process_page_with_weather_table(text, translator):
    """Find and process the weather table on any page."""
    lines = text.splitlines()

    table_start = None
    table_end = None

    for index, line in enumerate(lines):
        if TABLE_START_PATTERN.search(line):
            table_start = index
            break

    if table_start is None:
        return translate_paragraphs(text, translator)

    for index in range(table_start + 1, len(lines)):
        if TABLE_END_PATTERN.search(lines[index]):
            table_end = index
            break

    # If the expected ending heading is absent, don't guess the table
    # boundaries. Translate the page normally to avoid dropping content.
    if table_end is None:
        return translate_paragraphs(text, translator)

    before_table = "\n".join(lines[:table_start]).strip()
    table_lines = lines[table_start:table_end]
    after_table = "\n".join(lines[table_end:]).strip()

    sections = []

    if before_table:
        sections.append(
            translate_paragraphs(before_table, translator)
        )

    sections.append("WEATHER FORECAST TABLE")
    sections.extend(
        process_weather_table(table_lines, translator)
    )

    if after_table:
        sections.append(
            translate_paragraphs(after_table, translator)
        )

    return "\n\n".join(
        section for section in sections
        if section.strip()
    )


# ---------------------------------------------------------
# MAIN PIPELINE
# ---------------------------------------------------------

def translate_pdf_to_txt(input_pdf, output_txt):
    input_pdf = Path(input_pdf).expanduser()
    output_txt = Path(output_txt).expanduser()

    if not input_pdf.is_file():
        raise FileNotFoundError(
            f"Input PDF not found: {input_pdf}"
        )

    if input_pdf.resolve() == output_txt.resolve():
        raise ValueError(
            "Input PDF and output TXT must be different files."
        )

    pages = extract_pdf_pages(input_pdf)

    if not pages or not any(text for _, text in pages):
        raise ValueError(
            "No selectable text was found. This PDF may require OCR."
        )

    output_txt.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("Loading the local translation model...")
    start_time = time.perf_counter()

    translator = GurmukhiTranslator(batch_size=BATCH_SIZE)

    print(
        f"Model loaded in "
        f"{time.perf_counter() - start_time:.1f} seconds."
    )

    total_pages = len(pages)
    translation_start = time.perf_counter()

    with output_txt.open(
        "w",
        encoding="utf-8",
        newline="\n",
    ) as output:

        output.write("PUNJABI AGRICULTURAL WEATHER BULLETIN\n")
        output.write(f"Source PDF: {input_pdf.name}\n")
        output.write(f"Total pages: {total_pages}\n")
        output.write("=" * 65 + "\n")

        for page_number, page_text in pages:
            print(
                f"Processing page {page_number}/{total_pages}..."
            )

            output.write(
                f"\n\n{'=' * 20} PAGE "
                f"{page_number} {'=' * 20}\n\n"
            )

            if TABLE_START_PATTERN.search(page_text):
                translated_page = process_page_with_weather_table(
                    page_text,
                    translator,
                )
            else:
                translated_page = translate_paragraphs(
                    page_text,
                    translator,
                )

            output.write(translated_page)
            output.write("\n")

    elapsed = time.perf_counter() - translation_start

    print("\nTranslation completed.")
    print(f"Output saved to: {output_txt.resolve()}")
    print(f"Translation processing time: {elapsed:.1f} seconds.")


# ---------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------

if __name__ == "__main__":
    print("=" * 55)
    print("PUNJABI AGRICULTURAL BULLETIN TRANSLATOR")
    print("=" * 55)

    input_path = input(
        "\nEnter the full path of the Punjabi PDF: "
    ).strip().strip('"')

    output_path = input(
        "Enter the full path for the English TXT file: "
    ).strip().strip('"')

    try:
        translate_pdf_to_txt(input_path, output_path)

    except Exception as error:
        print(f"\nError: {error}")
        raise
