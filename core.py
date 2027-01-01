"""Пошук PDF, закладки за розміром шрифту та об'єднання. Без залежності від вікна."""
import os
import re
import sys
import importlib
import logging
import types
from collections import Counter
from dataclasses import dataclass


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


NO_LEVEL = (999.0, 999.0)  # діапазон, у який не потрапить жоден шрифт
MIN_SAMPLE_PAGES = 20  # на меншій вибірці заголовки коротких документів губляться


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Options:
    """Параметри закладок. h1 та h2 — межі розміру шрифту (від, до); h1=None — автоматично."""
    h1: tuple = None
    h2: tuple = NO_LEVEL
    sample_percent: int = 15
    recreate: bool = False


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


def sample_indices(total, percent):
    """Індекси percent% сторінок, рівномірно по всій книзі (але не менше MIN_SAMPLE_PAGES)."""
    count = min(total, max(MIN_SAMPLE_PAGES, -(-total * percent // 100)))
    return [i * total // count for i in range(count)]


def read_pages(path, total_pages, stop=None, indices=None):
    """Читає текст сторінок (усіх або лише indices): сторінки -> блоки -> рядки (див. read_line)."""
    manager = PDFResourceManager()
    device = PDFPageAggregator(manager, laparams=LAParams(all_texts=True))
    interpreter = PDFPageInterpreter(manager, device)
    pages = []
    numbers = range(total_pages) if indices is None else indices
    with open(path, "rb") as stream:
        for done, (index, page) in enumerate(
                zip(numbers, PDFPage.get_pages(stream, pagenos=indices)), 1):
            check_stop(stop)
            try:
                interpreter.process_page(page)
                pages.append(join_numbers(list(iter_blocks(device.get_result()))))
            except Exception as exc:
                print(f"  не вдалося прочитати текст (p.{index + 1}): {exc}")
                pages.append([])
            if done % 25 == 0:
                print(f"  прочитано сторінок: {done} з {len(numbers)}")
    return pages


def count_sizes(pages):
    """Повертає (кількість символів, кількість сторінок) для кожного розміру шрифту."""
    char_counts = Counter()
    page_appearances = Counter()
    for blocks in pages:
        on_page = Counter()
        for block in blocks:
            for line in block:
                on_page.update(line[2])
        char_counts.update(on_page)
        page_appearances.update(on_page.keys())
    return char_counts, page_appearances


def detect_heading_sizes(pages):
    """
    Аналізує вибірку сторінок і повертає (h1_min, h1_max, h2_min, h2_max).
    """
    char_counts, page_appearances = count_sizes(pages)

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
    if len(pages) > 5:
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
        return (h1_sz - 0.3, h1_sz + 1.5, *NO_LEVEL)  # Тільки H1
    else:
        # Якщо весь текст одного розміру
        return (body_size + 1.5, body_size + 4.0, body_size + 0.5, body_size + 1.49)


def analyze_fonts(path, percent, stop=None):
    """Визначає розміри шрифтів за percent% сторінок.

    Повертає (прочитано сторінок, усього, розміри, h1, h2). Розміри — від найбільшого до
    основного тексту: словники size, share (% символів), pages, example, body.
    """
    with open(path, "rb") as stream:
        total = len(PdfReader(stream).pages)
    indices = sample_indices(total, percent) if total else []
    pages = read_pages(path, total, stop, indices) if indices else []
    char_counts, page_appearances = count_sizes(pages)
    if not char_counts:
        raise ValueError("на вибраних сторінках немає тексту (можливо, це скан)")

    examples = {}
    for blocks in pages:
        for block in blocks:
            for size, text, *_ in block:
                if len(text) >= 2:
                    examples.setdefault(size, text)
    body = char_counts.most_common(1)[0][0]
    chars = sum(char_counts.values())
    sizes = [
        {"size": size, "share": 100 * char_counts[size] / chars, "pages": page_appearances[size],
         "example": examples.get(size, ""), "body": size == body}
        for size in sorted(char_counts, reverse=True) if size >= body]
    h1_min, h1_max, h2_min, h2_max = detect_heading_sizes(pages)
    return len(pages), total, sizes, (h1_min, h1_max), (h2_min, h2_max)


def count_bookmarks(path):
    """Швидко рахує закладки, не читаючи сторінок."""
    with open(path, "rb") as stream:
        outlines = PdfReader(stream).trailer["/Root"].get_object().get("/Outlines")
        queue = [outlines.get_object().get("/First")] if outlines is not None else []
        seen = set()
        while queue:
            ref = queue.pop()
            if ref is None or ref.get_object() is None or ref.idnum in seen:
                continue
            seen.add(ref.idnum)
            item = ref.get_object()
            queue += [item.raw_get(key) for key in ("/First", "/Next") if key in item]
        return len(seen)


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


def find_headings(pages, options):
    """Шукає заголовки за розміром шрифту: [рівень 1 або 2, назва, номер сторінки у файлі]."""
    if options.h1 is None:
        sample = [pages[i] for i in sample_indices(len(pages), options.sample_percent)]
        h1_min, h1_max, h2_min, h2_max = detect_heading_sizes(sample)
        mode = f"auto ({len(sample)} з {len(pages)} стор.)"
    else:
        (h1_min, h1_max), (h2_min, h2_max) = options.h1, options.h2
        mode = "manual"
    print(f"  {mode} font thresholds -> H1: [{h1_min}..{h1_max}], H2: [{h2_min}..{h2_max}]")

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
                    level = 1
                    has_h1 = True
                elif has_h1 and h2_min <= avg_size <= h2_max:
                    level = 2
                else:
                    current = None
                    continue
                if current is not None and current[0] == level:
                    current[1] += " " + text
                else:
                    current = [level, text, page_num]
                    toc.append(current)
    return toc


def build_bookmarks_auto(files, merged_pdf, stop=None, options=Options()):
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
        headings = []
        if options.recreate or not file_toc:
            headings = find_headings(read_pages(pdf_path, total_pages, stop), options)
        if file_toc and not headings:
            if options.recreate:
                print("  заголовків не знайдено, наявні закладки збережено")
            else:
                print("  bookmarks exist, copying...")
            # Файл уже оброблено: назва є єдиним коренем, вдруге не додаємо
            if [title for lvl, title, _ in file_toc if lvl == 1] == [title_str]:
                title_str = ""
        else:
            file_toc = headings
            for level, title, num in headings:
                mark = "  ★" if level == 1 else "    •"
                print(f"{mark} {title} (p.{page_offset + num})")

        if title_str:
            toc.append([1, title_str, page_offset + 1])
        base_shift = 1 if title_str else 0
        for level, title, num in file_toc:
            # -1 — закладка без сторінки; зсув вказав би на чужий файл
            toc.append([level + base_shift, title, page_offset + num if num > 0 else -1])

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


def process_file(path, stop=None, options=Options()):
    bn = os.path.basename(path)
    print(f"*** processing {bn} ***")
    build_bookmarks_auto([(path, file_title(path), 1, 5, 12)], path, stop, options)
    print("***********************\n")


def merge_files(paths, output, stop=None, on_file=None, options=Options()):
    """Об'єднує PDF у заданому порядку. За помилки чи зупинки output не змінюється."""
    def entries():
        for number, path in enumerate(paths, 1):
            check_stop(stop)
            if on_file is not None:
                on_file(number, path)
            yield path, file_title(path), 1, 5, 12

    build_bookmarks_auto(entries(), output, stop, options)


def file_size_mb(path):
    try:
        return f"{os.path.getsize(path) / 1048576:.2f}"
    except OSError:
        return "?"


def path_key(path):
    return os.path.normcase(os.path.realpath(path))
