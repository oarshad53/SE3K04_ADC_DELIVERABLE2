# Automated Dispensing Cabinet

## Launch the GUI

Open PowerShell in the project folder and run:

```powershell
python gui.py
```

Requires Python with Tkinter. Each launch starts with fresh inventory and logs.

## Quick use

1. **Login:** employee ID `N001`, PIN `1234`.
2. Select an item and quantity, then click **Dispense**.
3. Enter the **total removed**, then click **Close Drawer**. Inventory updates on closure.
4. Click **End Session** when finished.

- For timed closure, click **Record Removal**, then **Advance Simulated Time**. Time advances manually.
- Use **Simulation / Testing Controls** to test connection loss, faults, repair, and battery power.
- Drawer panels show inventory and limits. Low-stock warnings and monitoring messages update automatically.

- Works Cited:
- OpenAI. (2026). ChatGPT [Large language model]. https://chatgpt.com/
