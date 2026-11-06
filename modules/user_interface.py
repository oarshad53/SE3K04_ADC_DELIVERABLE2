"""Text-based interactive UI; the mock I/O adapter handles the terminal device."""


# This module displays the terminal menu and asks for text input.
# It does not decide whether medication requests are allowed.
class UserInterface:
    """Owns terminal menu wording and request presentation.

    Device access goes through UserIOAdapter; dispensing and inventory rules
    remain in their domain modules.
    """

    # Change menu wording here. If adding a new option, add its action
    # to main.py run_interactive() as well.
    MENU = """
=== ADC CLASSROOM SIMULATOR ===
 1. Log in (ID + PIN)
 2. Request medication/item
 3. Simulate number of units removed
 4. Close drawer
 5. Advance simulated time
 6. End dispensing session
 7. View inventory
 8. View local event logs
 9. Toggle monitoring-system connection
10. Inject maintenance-required drawer fault
11. Request maintenance
12. Complete repair
13. Toggle direct power
14. View current system status
15. Simulate receiving authorized ID list
 0. Exit
"""

    def __init__(self, adapter):
        # The terminal reader is kept in _adapter. Callers use prompt() and
        # displayStatus() without knowing how characters are read or printed.
        self._adapter = adapter

    # main.py run_interactive() calls getUserRequest() to show this menu
    # and receive the chosen option as text.
    def getUserRequest(self):
        """Display the menu and return a stripped choice string through the I/O adapter."""
        self._adapter.writeDisplay(self.MENU)
        return self._adapter.readText("Select an option: ")

    def prompt(self, label):
        """Read stripped text through the adapter using the supplied label."""
        return self._adapter.readText(label)

    def displayStatus(self, message):
        """Write message through the adapter; return None."""
        self._adapter.writeDisplay(message)
