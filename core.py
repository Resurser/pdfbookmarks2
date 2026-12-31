"""Пошук PDF, закладки за розміром шрифту та об'єднання. Без залежності від вікна."""
import os
import re
import sys
import importlib
import logging
import types
from collections import Counter


def import_pdfminer():
    """Імпортує pdfminer.six без бібліотек, які не збираються для Android.

    cryptography потрібна лише для PDF з шифруванням AES (про них повідомить pypdf),
    charset_normalizer — лише для виводу в XML та HTML, якого тут немає.
    """
    ciphers = "cryptography.hazmat.primitives.ciphers"
    stubs = {}
    try:
        importlib.import_module(ciphers)
    except ImportError:
        parts = ciphers.split(".")
        for end in range(1, len(parts) + 1):
            stubs[".".join(parts[:end])] = {}
        stubs["cryptography.hazmat.backends"] = {"default_backend": None}
        stubs[ciphers] = {"Cipher": None, "algorithms": None, "modes": None}
    try:
        importlib.import_module("charset_normalizer")
    except ImportError:
        stubs["charset_normalizer"] = {"detect": lambda _data: {"encoding": None}}

    saved = {name: sys.modules.get(name) for name in stubs}
    for name, attributes in stubs.items():
        sys.modules[name] = types.ModuleType(name)
        vars(sys.modules[name]).update(attributes)
    try:
        importlib.import_module("pdfminer.pdfdocument")
    finally:
        # Прибираємо заглушки, щоб pypdf не сприйняв їх за справжні бібліотеки
        for name, module in saved.items():
            if module is None:
                del sys.modules[name]
            else:
                sys.modules[name] = module


import_pdfminer()

from pdfminer.converter import PDFPageAggregator  # noqa: E402
from pdfminer.layout import LAParams, LTChar, LTFigure, LTTextBox, LTTextLine  # noqa: E402
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager  # noqa: E402
from pdfminer.pdfpage import PDFPage  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
from pypdf.generic import Fit  # noqa: E402

# Дрібні попередження про неідеальні PDF лише засмічують вивід
for _name in ("pypdf", "pdfminer"):
    logging.getLogger(_name).setLevel(logging.ERROR)


class Cancelled(Exception):
    pass


def check_stop(stop):
    if stop is not None and stop.is_set():
        raise Cancelled


def clean_text(s):
    result = re.sub(r"(\W)\1+", r"\1", s)
    if "=" in result:
        return ""
    return " ".join(result.split())


def half_point(size):
    # Округлюємо до 0.5 pt, щоб уникнути дрібних похибок рендерингу PDF
    return round(size * 2) / 2


def read_line(line):
    """Повертає [середній розмір, текст, Counter символів за розміром, x, y] або None."""
    sizes = Counter()
    weighted = 0.0
    for char in line:
        if isinstance(char, LTChar) and char.get_text().strip():
            sizes[half_point(char.size)] += 1
            weighted += char.size
    total = sum(sizes.values())
    if not total:
        return None
    # (cid:N) — символ, для якого у шрифті немає відповідника в Unicode
    text = clean_text(re.sub(r"\(cid:\d+\)", "", line.get_text()))
    return [half_point(weighted / total), text, sizes, line.x0, line.y0]


def iter_blocks(container):
    for item in container:
        if isinstance(item, LTTextBox):
            lines = [read_line(line) for line in item if isinstance(line, LTTextLine)]
            yield [line for line in lines if line]
        elif isinstance(item, LTFigure):
            yield from iter_blocks(item)


def join_numbers(blocks):
    """Приєднує номер розділу до назви: pdfminer розділяє їх, якщо між ними широкий відступ."""
    lines = [line for block in blocks for line in block]
    for number in lines:
        if not re.fullmatch(r"(\d+|[A-ZА-Я])(\.\d+)*\.?", number[1]):
            continue
        size, _text, _sizes, x, y = number
        titles = [line for line in lines
                  if line[1] and line[0] == size and abs(line[4] - y) < size / 2
                  and 0 < line[3] - x < size * 6]
        if titles:
            title = min(titles, key=lambda line: line[3])
            title[1] = f"{number[1]} {title[1]}"
            number[1] = ""
    return blocks


def read_pages(path, total_pages, stop=None):
    """Читає текст усіх сторінок: список сторінок -> блоків -> рядків (див. read_line)."""
    manager = PDFResourceManager()
    device = PDFPageAggregator(manager, laparams=LAParams(all_texts=True))
    interpreter = PDFPageInterpreter(manager, device)
    pages = []
    with open(path, "rb") as stream:
        for number, page in enumerate(PDFPage.get_pages(stream), 1):
            check_stop(stop)
            if number > total_pages:
                break
            try:
                interpreter.process_page(page)
                pages.append(join_numbers(list(iter_blocks(device.get_result()))))
            except Exception as exc:
                print(f"  не вдалося прочитати текст (p.{number}): {exc}")
                pages.append([])
            if number % 25 == 0:
                print(f"  прочитано сторінок: {number} з {total_pages}")
    return pages


def detect_heading_sizes(pages, sample_pages=40):
    """
    Аналізує сторінки і повертає (h1_min, h1_max, h2_min, h2_max).
    """
    char_counts = Counter()
    page_appearances = Counter()

    # Беремо вибірку сторінок рівномірно по всій книзі
    step = max(1, len(pages) // sample_pages)
    sampled_indices = range(0, len(pages), step)

    for page_idx in sampled_indices:
        on_page = Counter()
        for block in pages[page_idx]:
            for line in block:
                on_page.update(line[2])
        char_counts.update(on_page)
        page_appearances.update(on_page.keys())

    if not char_counts:
        return (12.0, 14.0, 9.5, 11.9)

    # Найпоширеніший шрифт за кількістю символів — основний текст
    body_size = char_counts.most_common(1)[0][0]
    total_chars = sum(char_counts.values())

    # Кандидати в заголовки: помітно більші за основний текст, але не займають >15% усього тексту
    candidates = [
        sz for sz, cnt in char_counts.items()
        if sz >= body_size + 1.0 and (cnt / total_chars) < 0.15
    ]
    candidates.sort(reverse=True)

    # Відсіюємо гігантські шрифти обкладинки, які зустрічаються лише на 1 сторінці (якщо книга велика)
    if len(sampled_indices) > 5:
        regular_candidates = [sz for sz in candidates if page_appearances.get(sz, 0) >= 2]
        if regular_candidates:
            candidates = regular_candidates

    if len(candidates) >= 2:
        h1_sz = candidates[0]
        h2_sz = candidates[1]
        return (h1_sz - 0.3, h1_sz + 1.5, h2_sz - 0.3, h1_sz - 0.31)
    elif len(candidates) == 1:
        h1_sz = candidates[0]
        # Якщо знайдено лише один великий шрифт, H2 шукаємо в проміжку між body та H1
        h2_guess = round(((body_size + h1_sz) / 2) * 2) / 2
        if h2_guess > body_size + 0.4:
            return (h1_sz - 0.3, h1_sz + 1.5, h2_guess - 0.2, h1_sz - 0.31)
        return (h1_sz - 0.3, h1_sz + 1.5, 999.0, 999.0)  # Тільки H1
    else:
        # Якщо весь текст одного розміру
        return (body_size + 1.5, body_size + 4.0, body_size + 0.5, body_size + 1.49)


def read_toc(reader):
    """Наявні закладки як [рівень, назва, сторінка]; сторінка -1 — без призначення."""
    toc = []

    def walk(items, level):
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
            else:
                index = reader.get_destination_page_number(item)
                page_num = index + 1 if index is not None and index >= 0 else -1
                toc.append([level, str(item.title or ""), page_num])

    walk(reader.outline, 1)
    return toc


def write_toc(writer, toc):
    parents = []
    for level, title, page_num in toc:
        del parents[level - 1:]
        parent = parents[-1] if parents else None
        if page_num > 0:
            top = float(writer.pages[page_num - 1].mediabox.top)
            item = writer.add_outline_item(
                title, page_num - 1, parent, fit=Fit.xyz(left=0, top=top, zoom=0), is_open=False)
        else:
            item = writer.add_outline_item(title, None, parent, is_open=False)
        parents.append(item)


def find_headings(pages, h1_level):
    """Шукає заголовки за розміром шрифту: [рівень, назва, номер сторінки у файлі]."""
    h1_min, h1_max, h2_min, h2_max = detect_heading_sizes(pages)
    print(f"  auto font thresholds -> H1: [{h1_min}..{h1_max}], H2: [{h2_min}..{h2_max}]")

    toc = []
    has_h1 = False
    for page_num, blocks in enumerate(pages, 1):
        for block in blocks:
            # Сусідні рядки одного рівня в межах блоку — один заголовок
            current = None
            for avg_size, text, *_ in block:
                if len(text) < 2:
                    continue
                if h1_min <= avg_size <= h1_max:
                    level = h1_level
                    has_h1 = True
                elif has_h1 and h2_min <= avg_size <= h2_max:
                    level = h1_level + 1
                else:
                    current = None
                    continue
                if current is not None and current[0] == level:
                    current[1] += " " + text
                else:
                    current = [level, text, page_num]
                    toc.append(current)
    return toc


def build_bookmarks_auto(files, merged_pdf, stop=None):
    writer = PdfWriter()
    toc = []

    for pdf_path, title_str, new_bookmarks, start_page, fallback_h1 in files:
        check_stop(stop)
        print(f">>> {pdf_path} ...")
        reader = PdfReader(pdf_path)
        total_pages = len(reader.pages)
        if not total_pages:
            raise ValueError("у файлі не знайдено сторінок")
        page_offset = len(writer.pages)

        file_toc = read_toc(reader)
        # Файл уже оброблено: назва є єдиним коренем, вдруге не додаємо
        if title_str and [title for lvl, title, _ in file_toc if lvl == 1] == [title_str]:
            title_str = ""
        if title_str:
            toc.append([1, title_str, page_offset + 1])
        base_shift = 1 if title_str else 0

        if file_toc:
            print("  bookmarks exist, copying...")
            file_toc = [[lvl + base_shift, title, num] for lvl, title, num in file_toc]
        else:
            file_toc = find_headings(read_pages(pdf_path, total_pages, stop), 1 + base_shift)
            for level, title, num in file_toc:
                mark = "  ★" if level == 1 + base_shift else "    •"
                print(f"{mark} {title} (p.{page_offset + num})")

        for level, title, num in file_toc:
            # -1 — закладка без сторінки; зсув вказав би на чужий файл
            toc.append([level, title, page_offset + num if num > 0 else -1])

        writer.append(reader, import_outline=False)

    check_stop(stop)
    write_toc(writer, toc)

    tmp_pdf = merged_pdf + ".tmp"
    try:
        writer.write(tmp_pdf)
        os.replace(tmp_pdf, merged_pdf)
    finally:
        if os.path.exists(tmp_pdf):
            os.remove(tmp_pdf)


def search_pdfs(folder, name_filter="", recursive=True, stop=None):
    """Повертає PDF у папці, назва яких містить name_filter (без урахування регістру)."""
    needle = name_filter.strip().casefold()
    found = []
    for root, dirs, names in os.walk(folder):
        if stop is not None and stop.is_set():
            break
        if not recursive:
            dirs.clear()
        for name in names:
            if name.lower().endswith(".pdf") and needle in name.casefold():
                found.append(os.path.join(root, name))
    return sorted(found)


def file_title(path):
    return os.path.splitext(os.path.basename(path))[0]


def process_file(path, stop=None):
    bn = os.path.basename(path)
    print(f"*** processing {bn} ***")
    build_bookmarks_auto([(path, file_title(path), 1, 5, 12)], path, stop)
    print("***********************\n")


def merge_files(paths, output, stop=None, on_file=None):
    """Об'єднує PDF у заданому порядку. За помилки чи зупинки output не змінюється."""
    def entries():
        for number, path in enumerate(paths, 1):
            check_stop(stop)
            if on_file is not None:
                on_file(number, path)
            yield path, file_title(path), 1, 5, 12

    build_bookmarks_auto(entries(), output, stop)


def file_size_mb(path):
    try:
        return f"{os.path.getsize(path) / 1048576:.2f}"
    except OSError:
        return "?"


def path_key(path):
    return os.path.normcase(os.path.realpath(path))
