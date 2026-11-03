"""Simulated scanner/keypad/display, with star-masked PIN input on Windows."""
from getpass import getpass
import os


class UserIOAdapter:
    def readID(self):
        return input("Employee ID: ").strip()

    def readPIN(self):
        if os.name != "nt":
            # Cross-platform fallback hides the characters rather than echoing stars.
            return getpass("4-digit PIN (hidden): ")
        import msvcrt
        print("4-digit PIN: ", end="", flush=True)
        digits = []
        while True:
            key = msvcrt.getwch()
            if key == "\x03":
                raise KeyboardInterrupt
            if key == "\x1a":
                raise EOFError
            if key in ("\r", "\n"):
                print()
                return "".join(digits)
            if key == "\x08":
                if digits:
                    digits.pop()
                    print("\b \b", end="", flush=True)
            elif key in ("\x00", "\xe0"):
                msvcrt.getwch()  # discard a special-key sequence
            elif key.isdigit() and len(digits) < 4:
                digits.append(key)
                print("*", end="", flush=True)

    def writeDisplay(self, message):
        print(message)
