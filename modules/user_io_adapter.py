"""Simulated scanner/keypad/display, with star-masked PIN input on Windows."""
from getpass import getpass
import os


class UserIOAdapter:
    """Isolates terminal input/output and platform-specific PIN masking.

    The presentation layer uses text operations without depending on how the
    terminal reads, masks, or displays individual characters.
    """

    def readText(self, prompt):
        """Display prompt and return stripped terminal input; EOF/interrupt propagate."""
        return input(prompt).strip()

    def readID(self):
        """Return stripped employee-ID input."""
        return self.readText("Employee ID: ")

    # Terminal-specific masking, backspace, and cancellation stay behind readPIN.
    # A replacement input device must preserve its returned string and interruption
    # behavior so authentication and the application loop can remain unchanged.
    def readPIN(self):
        """Return entered PIN; mask input on Windows, hide it on other platforms.

        KeyboardInterrupt/EOFError propagate so the application can close cleanly."""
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
        """Print message followed by a newline; return None."""
        print(message)
