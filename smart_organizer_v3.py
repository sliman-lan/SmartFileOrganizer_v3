import os
import shutil
import hashlib
import re
import json
from pathlib import Path
from datetime import datetime
from tkinter import Tk, filedialog, Button, Label, BooleanVar, Checkbutton, messagebox, Frame, Toplevel
from tkinter.ttk import Progressbar, Treeview, Notebook, Style, Scrollbar
import threading

# ========== إعدادات ثابتة ==========
CONFIG_FILE = "config.json"
UNDO_LOG_FILE = "undo_log.json"

# ========== تصنيفات الملفات ==========
FILE_CATEGORIES = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".ico", ".tiff", ".webp"],
    "Screenshots": [],
    "Documents": [".pdf", ".docx", ".doc", ".txt", ".xlsx", ".xls", ".pptx", ".ppt", ".csv", ".rtf"],
    "Videos": [".mp4", ".mov", ".avi", ".mkv", ".flv", ".wmv", ".webm"],
    "Music": [".mp3", ".wav", ".aac", ".flac", ".ogg", ".wma"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"],
    "Executables": [".exe", ".msi", ".bat", ".cmd", ".apk"],
    "Code": [".py", ".js", ".html", ".css", ".java", ".cpp", ".json", ".xml", ".yaml", ".sql"],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
    "Torrents": [".torrent"],
    "DiskImages": [".iso", ".img", ".vhd", ".vmdk"],
    "Databases": [".db", ".sqlite", ".sqlite3", ".mdb", ".accdb"],
}

SCREENSHOT_KEYWORDS = [
    "screenshot", "screen shot", "snip", "capture", "printscreen",
    "لقطة شاشة", "لقطة", "سكرين", "اسكرين", "تصوير الشاشة"
]

def is_screenshot(filename):
    name_lower = filename.lower()
    return any(keyword in name_lower for keyword in SCREENSHOT_KEYWORDS)

def get_file_hash(filepath):
    hasher = hashlib.md5()
    try:
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(4096), b''):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return None

def preview_organization(folder_path, remove_duplicates, separate_screenshots):
    actions = []
    if not os.path.exists(folder_path):
        return actions

    all_files = []
    for root, dirs, files in os.walk(folder_path):
        # تجاهل المجلدات التي أنشأها البرنامج
        dirs[:] = [d for d in dirs if d not in FILE_CATEGORIES and d != "Others" and d != "Screenshots" and d != "_Deleted"]
        for f in files:
            all_files.append(os.path.join(root, f))

    hashes = {}
    for file_path in all_files:
        filename = os.path.basename(file_path)
        ext = Path(filename).suffix.lower()

        # فحص التكرار
        if remove_duplicates:
            fhash = get_file_hash(file_path)
            if fhash is not None:
                if fhash in hashes:
                    actions.append({
                        'action': 'delete',
                        'source': file_path,
                        'dest': None,
                        'reason': f'ملف مكرر (مطابق لـ {os.path.basename(hashes[fhash])})'
                    })
                    continue
                else:
                    hashes[fhash] = file_path

        # تحديد المجلد الهدف
        target_folder = os.path.join(folder_path, "Others")
        if separate_screenshots and ext in FILE_CATEGORIES["Images"] and is_screenshot(filename):
            target_folder = os.path.join(folder_path, "Screenshots")
        else:
            for category, extensions in FILE_CATEGORIES.items():
                if category == "Images":
                    continue
                if ext in extensions:
                    target_folder = os.path.join(folder_path, category)
                    break
            if target_folder.endswith("Others") and ext in FILE_CATEGORIES["Images"]:
                target_folder = os.path.join(folder_path, "Images")

        dest_filename = filename
        dest = os.path.join(target_folder, dest_filename)
        if os.path.exists(dest) and os.path.normpath(dest) != os.path.normpath(file_path):
            base, ext_orig = os.path.splitext(filename)
            counter = 1
            while os.path.exists(os.path.join(target_folder, f"{base}_{counter}{ext_orig}")):
                counter += 1
            dest_filename = f"{base}_{counter}{ext_orig}"
            dest = os.path.join(target_folder, dest_filename)

        if os.path.normpath(file_path) != os.path.normpath(dest):
            actions.append({
                'action': 'move',
                'source': file_path,
                'dest': dest,
                'reason': f'نقل إلى {os.path.basename(target_folder)}'
            })

    return actions

def apply_actions(actions, progress_callback, done_callback):
    log_entries = []
    total = len(actions)
    deleted_folder = ""
    # تحديد مجلد السلة إن وجدت عمليات حذف
    has_delete = any(act['action'] == 'delete' for act in actions)
    if has_delete:
        # إنشاء مجلد السلة داخل مجلد المصدر (نأخذ مسار أول مصدر)
        base_folder = os.path.dirname(actions[0]['source'])
        deleted_folder = os.path.join(base_folder, "_Deleted")
        os.makedirs(deleted_folder, exist_ok=True)

    for i, act in enumerate(actions):
        try:
            if act['action'] == 'move':
                os.makedirs(os.path.dirname(act['dest']), exist_ok=True)
                shutil.move(act['source'], act['dest'])
                log_entries.append({
                    'type': 'move',
                    'original': act['source'],
                    'destination': act['dest'],
                    'timestamp': datetime.now().isoformat()
                })
            elif act['action'] == 'delete':
                # ننقل إلى سلة المهملات بدلاً من الحذف
                dest_in_deleted = os.path.join(deleted_folder, os.path.basename(act['source']))
                # معالجة التكرار في السلة
                if os.path.exists(dest_in_deleted):
                    base, ext = os.path.splitext(os.path.basename(act['source']))
                    counter = 1
                    while os.path.exists(os.path.join(deleted_folder, f"{base}_{counter}{ext}")):
                        counter += 1
                    dest_in_deleted = os.path.join(deleted_folder, f"{base}_{counter}{ext}")
                shutil.move(act['source'], dest_in_deleted)
                log_entries.append({
                    'type': 'delete',
                    'original': act['source'],
                    'destination': dest_in_deleted,
                    'timestamp': datetime.now().isoformat()
                })
        except Exception as e:
            print(f"فشل: {act['source']} -> {e}")
        progress_callback(i+1, total)

    if log_entries:
        try:
            with open(UNDO_LOG_FILE, 'w', encoding='utf-8') as f:
                json.dump(log_entries, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print("لم يتم حفظ سجل التراجع:", e)

    done_callback("✅ تم تنفيذ جميع التغييرات المختارة.")

# ========== واجهة المستخدم ==========
class FileOrganizerApp:
    def __init__(self, root):
        self.root = root
        root.title("مدير الملفات الذكي v3.0")
        root.geometry("580x450")
        root.resizable(False, False)

        self.style = Style()
        self.current_theme = "light"
        self.set_light_theme()

        self.folder_path = ""
        self.load_config()
        self.create_widgets()

    def set_light_theme(self):
        self.style.theme_use('clam')
        self.root.configure(bg='#f0f0f0')
        self.style.configure('TFrame', background='#f0f0f0')
        self.style.configure('TLabel', background='#f0f0f0', foreground='#222222')
        self.style.configure('TCheckbutton', background='#f0f0f0', foreground='#222222')
        self.style.configure('TButton', background='#e0e0e0', foreground='#222222')
        self.style.map('TButton', background=[('active', '#d0d0d0')])
        self.current_theme = "light"

    def set_dark_theme(self):
        self.style.theme_use('clam')
        self.root.configure(bg='#2e2e2e')
        self.style.configure('TFrame', background='#2e2e2e')
        self.style.configure('TLabel', background='#2e2e2e', foreground='#f0f0f0')
        self.style.configure('TCheckbutton', background='#2e2e2e', foreground='#f0f0f0')
        self.style.configure('TButton', background='#4a4a4a', foreground='#f0f0f0')
        self.style.map('TButton', background=[('active', '#5a5a5a')])
        self.current_theme = "dark"

    def toggle_theme(self):
        if self.current_theme == "light":
            self.set_dark_theme()
            self.theme_btn.config(text="☀️ وضع فاتح")
        else:
            self.set_light_theme()
            self.theme_btn.config(text="🌙 وضع داكن")

    def load_config(self):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                self.folder_path = config.get('last_folder', '')
                self.remove_dup_val = config.get('remove_duplicates', True)
                self.sep_screenshots_val = config.get('separate_screenshots', True)
        except:
            self.remove_dup_val = True
            self.sep_screenshots_val = True

    def save_config(self):
        config = {
            'last_folder': self.folder_path,
            'remove_duplicates': self.remove_dup.get(),
            'separate_screenshots': self.sep_screenshots.get()
        }
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False)
        except Exception as e:
            print("فشل حفظ الإعدادات:", e)

    def undo_last_operation(self):
        if not os.path.exists(UNDO_LOG_FILE):
            messagebox.showinfo("تراجع", "لا توجد عملية للتراجع عنها.")
            return
        try:
            with open(UNDO_LOG_FILE, 'r', encoding='utf-8') as f:
                log_entries = json.load(f)
        except:
            messagebox.showerror("خطأ", "ملف السجل تالف.")
            return

        if not log_entries:
            messagebox.showinfo("تراجع", "لا توجد عملية للتراجع عنها.")
            return

        undone = 0
        for entry in reversed(log_entries):
            try:
                if entry['type'] == 'move' and entry.get('destination'):
                    if os.path.exists(entry['destination']):
                        os.makedirs(os.path.dirname(entry['original']), exist_ok=True)
                        shutil.move(entry['destination'], entry['original'])
                        undone += 1
                elif entry['type'] == 'delete' and entry.get('destination'):
                    if os.path.exists(entry['destination']):
                        os.makedirs(os.path.dirname(entry['original']), exist_ok=True)
                        shutil.move(entry['destination'], entry['original'])
                        undone += 1
            except Exception as e:
                print(f"فشل تراجع {entry}: {e}")

        try:
            os.remove(UNDO_LOG_FILE)
        except:
            pass

        messagebox.showinfo("تراجع", f"تم التراجع عن {undone} إجراء.")

    def create_widgets(self):
        notebook = Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        # ---------- تبويب التنظيم ----------
        tab_organize = Frame(notebook)
        notebook.add(tab_organize, text="  🧹 التنظيم  ")

        Label(tab_organize, text="📂 مدير الملفات الذكي", font=("Arial", 16, "bold")).pack(pady=10)

        frame_folder = Frame(tab_organize)
        frame_folder.pack(pady=5, fill="x", padx=20)
        Button(frame_folder, text="📁 اختر المجلد", command=self.choose_folder).pack(side="left", padx=5)
        self.folder_label = Label(frame_folder, text=self.folder_path if self.folder_path else "لم يتم اختيار مجلد", fg="gray")
        self.folder_label.pack(side="left", fill="x", expand=True)

        options_frame = Frame(tab_organize)
        options_frame.pack(pady=10, fill="x", padx=20)
        self.remove_dup = BooleanVar(value=self.remove_dup_val)
        Checkbutton(options_frame, text="🧹 حذف الملفات المكررة", variable=self.remove_dup).pack(anchor="w")
        self.sep_screenshots = BooleanVar(value=self.sep_screenshots_val)
        Checkbutton(options_frame, text="🖼️ فرز لقطات الشاشة في مجلد مستقل", variable=self.sep_screenshots).pack(anchor="w", pady=5)

        btn_frame = Frame(tab_organize)
        btn_frame.pack(pady=10)
        self.start_btn = Button(btn_frame, text="🚀 بدء التنظيم", command=self.start_organizing, state="disabled", bg="#4CAF50", fg="white")
        self.start_btn.pack(side="left", padx=5)
        self.preview_btn = Button(btn_frame, text="🔍 معاينة", command=self.show_preview, state="disabled", bg="#2196F3", fg="white")
        self.preview_btn.pack(side="left", padx=5)

        self.progress = Progressbar(tab_organize, length=500, mode='determinate')
        self.progress.pack(pady=5, padx=20)
        self.status_label = Label(tab_organize, text="", fg="blue")
        self.status_label.pack()

        # ---------- تبويب الإعدادات ----------
        tab_settings = Frame(notebook)
        notebook.add(tab_settings, text="  ⚙️ الإعدادات  ")

        Label(tab_settings, text="الإعدادات العامة", font=("Arial", 14, "bold")).pack(pady=10)
        self.theme_btn = Button(tab_settings, text="🌙 وضع داكن", command=self.toggle_theme)
        self.theme_btn.pack(pady=5)
        Button(tab_settings, text="💾 حفظ الإعدادات الحالية", command=self.save_config).pack(pady=5)
        Button(tab_settings, text="↩️ تراجع عن آخر عملية", command=self.undo_last_operation, bg="#FF9800", fg="white").pack(pady=5)

        Label(tab_settings, text="\nحول البرنامج", font=("Arial", 14, "bold")).pack(pady=10)
        Label(tab_settings, text="Smart File Organizer v3.0\nتطوير: اسمك هنا\n© 2025", fg="gray").pack()

    def choose_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.folder_path = path
            self.folder_label.config(text=path)
            self.start_btn.config(state="normal")
            self.preview_btn.config(state="normal")

    def show_preview(self):
        if not self.folder_path:
            return
        actions = preview_organization(self.folder_path, self.remove_dup.get(), self.sep_screenshots.get())
        if not actions:
            messagebox.showinfo("معاينة", "لا توجد تغييرات مقترحة.")
            return

        preview_window = Toplevel(self.root)
        preview_window.title("معاينة التغييرات")
        preview_window.geometry("750x450")

        Label(preview_window, text="اختر الإجراءات المطلوب تنفيذها:", font=("Arial", 12, "bold")).pack(pady=5)

        tree_frame = Frame(preview_window)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=5)

        tree = Treeview(tree_frame, columns=("action", "reason", "source", "dest"), show="headings")
        tree.heading("action", text="الإجراء")
        tree.heading("reason", text="السبب")
        tree.heading("source", text="المصدر")
        tree.heading("dest", text="الوجهة")
        tree.column("action", width=80)
        tree.column("reason", width=150)
        tree.column("source", width=250)
        tree.column("dest", width=250)

        scrollbar = Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        check_vars = []
        for act in actions:
            var = BooleanVar(value=True)
            check_vars.append((var, act))
            action_text = "➡️ نقل" if act['action'] == 'move' else "🗑️ سلة"
            tree.insert("", "end", values=(action_text, act['reason'], act['source'], act['dest'] or os.path.join(os.path.dirname(act['source']), "_Deleted")))

        button_frame = Frame(preview_window)
        button_frame.pack(pady=10)

        def execute_selected():
            selected = [act for var, act in check_vars if var.get()]
            if not selected:
                messagebox.showwarning("تحذير", "لم تختر أي إجراء.")
                return
            preview_window.destroy()
            self.start_btn.config(state="disabled")
            self.preview_btn.config(state="disabled")
            thread = threading.Thread(target=apply_actions,
                                     args=(selected, self.update_progress, self.done))
            thread.daemon = True
            thread.start()

        Button(button_frame, text="✅ تنفيذ المختار", command=execute_selected, bg="#4CAF50", fg="white").pack(side="left", padx=5)
        Button(button_frame, text="إلغاء", command=preview_window.destroy, bg="#f44336", fg="white").pack(side="left", padx=5)

    def update_progress(self, current, total):
        self.progress['value'] = (current / total) * 100
        self.status_label.config(text=f"⏳ {current}/{total}")
        self.root.update_idletasks()

    def done(self, message):
        self.progress['value'] = 0
        self.status_label.config(text="")
        self.start_btn.config(state="normal")
        self.preview_btn.config(state="normal")
        messagebox.showinfo("اكتمل", message)

    def start_organizing(self):
        if not self.folder_path:
            return
        self.start_btn.config(state="disabled")
        self.preview_btn.config(state="disabled")
        actions = preview_organization(self.folder_path, self.remove_dup.get(), self.sep_screenshots.get())
        if not actions:
            messagebox.showinfo("معلومات", "لا توجد تغييرات لتنفيذها.")
            self.start_btn.config(state="normal")
            self.preview_btn.config(state="normal")
            return
        thread = threading.Thread(target=apply_actions,
                                 args=(actions, self.update_progress, self.done))
        thread.daemon = True
        thread.start()

if __name__ == "__main__":
    root = Tk()
    app = FileOrganizerApp(root)
    root.mainloop()