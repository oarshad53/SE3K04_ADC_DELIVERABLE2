"""Text-based interactive UI; the mock I/O adapter handles the terminal device."""


class UserInterface:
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
        self.adapter = adapter

    def getUserRequest(self):
        self.adapter.writeDisplay(self.MENU)
        return input("Select an option: ").strip()

    def prompt(self, label):
        return input(label).strip()

    def displayStatus(self, message):
        self.adapter.writeDisplay(message)
