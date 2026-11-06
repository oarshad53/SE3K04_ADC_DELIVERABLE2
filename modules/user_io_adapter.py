"""Simulated scanner/keypad/display, with star-masked PIN input on Windows."""
from getpass import getpass
import os


# This module reads terminal input and prints output.
# It hides the operating-system details of reading and masking PIN characters.
class UserIOAdapter:
    """Isolates terminal input/output and platform-specific PIN masking.

    The presentation layer uses text operations without depending on how the
    terminal reads, masks, or displays individual characters.
    """

    # user_interface.py prompt() calls readText() to collect an answer.
    # writeDisplay() prints messages; readID() and readPIN() collect login details.
    def readText(self, prompt):
        """Display prompt and return stripped terminal input; EOF/interrupt propagate."""
        return input(prompt).strip()

    def readID(self):
        """Return stripped employee-ID input."""
        return self.readText("Employee ID: ")

    # main.py run_interactive() calls readPIN() and sends the result to authentication.
    # To change PIN masking or key handling, start here; PIN validation is elsewhere.
    def readPIN(self):
        """Return entered PIN; mask input on Windows, hide it on other platforms.

        Windows input handles backspace, discards special-key sequences, and
        accepts at most four digit characters. KeyboardInterrupt/EOFError
        propagate so the application can close cleanly."""
        if os.name != "nt":
            return getpass("4-digit PIN (hidden): ")
        import msvcrt
        print("4-digit PIN: ", end="", flush=True)
        # Typed PIN characters stay in this local list until Enter is pressed.
        # On Windows the screen shows stars rather than the digits.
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
                msvcrt.getwch()
            elif key.isdigit() and len(digits) < 4:
                digits.append(key)
                print("*", end="", flush=True)

    def writeDisplay(self, message):
        """Print message followed by a newline; return None."""
        print(message)
