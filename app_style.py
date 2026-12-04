from tkinter import ttk

def apply_style(root):
    root.option_add('*Font',('Segoe UI',10))
    style=ttk.Style(root);style.theme_use('clam')
    style.configure('Treeview',rowheight=29,font=('Segoe UI',10))
    style.configure('Treeview.Heading',font=('Segoe UI',10,'bold'))
    style.configure('TButton',padding=(10,6))
    style.configure('TLabelframe.Label',font=('Segoe UI',10,'bold'))
