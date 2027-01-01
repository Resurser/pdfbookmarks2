"""Запускає зібраний .exe, чекає на вікно програми, робить знімок і закриває її."""
import ctypes
import subprocess
import sys
import time

from PIL import ImageGrab

TITLE = "Закладки PDF"


def main():
    process = subprocess.Popen([sys.argv[1]])
    user32 = ctypes.windll.user32
    try:
        deadline = time.monotonic() + 60
        while not user32.FindWindowW(None, TITLE):
            if process.poll() is not None:
                sys.exit(f"Програма завершилася з кодом {process.returncode}")
            if time.monotonic() > deadline:
                sys.exit("Вікно програми не з'явилося")
            time.sleep(0.5)
        time.sleep(5)
        ImageGrab.grab().save("smoke.png")
        window = user32.FindWindowW(None, TITLE)
        if process.poll() is not None or not window:
            sys.exit("Програма закрилася одразу після запуску")
        user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE
        code = process.wait(timeout=20)
        if code:
            sys.exit(f"Під час закриття програма повернула код {code}")
        print("EXE OK")
    finally:
        if process.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], check=False)


if __name__ == "__main__":
    main()
