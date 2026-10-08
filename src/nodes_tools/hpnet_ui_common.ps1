if (-not ('HPNetWindowsIdentity' -as [type])) {
    Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public static class HPNetWindowsIdentity { [DllImport("shell32.dll", CharSet=CharSet.Unicode)] public static extern int SetCurrentProcessExplicitAppUserModelID(string id); }'
}

# D1 design system for the three HPNet Windows Forms tools (see DESIGN.md): the
# same light/dark tokens and Be Vietnam Pro face as the launcher, drawn by hand
# where native Windows controls ignore colours (buttons, checks, progress, frames).
if (-not ('HPNetUi' -as [type])) {
    Add-Type -ReferencedAssemblies System.Windows.Forms, System.Drawing -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

public static class HPNetUi
{
    public const int StepShift = 26;
    public static bool Dark;
    public static Color Canvas, Surface, Sunk, Hairline, Border, BorderStrong, Ink, Secondary, Muted, Accent,
        Disabled, DisabledSurface, OnPrimary, PrimaryHover, PrimaryPressed, Tint, PressedTint,
        Ok, OkTint, Warn, WarnTint, Error, ErrorTint, Note, TooltipBack, TooltipText;

    static Color H(string hex) { return ColorTranslator.FromHtml(hex); }

    public static void SetPalette(bool dark)
    {
        Dark = dark;
        if (!dark)
        {
            Canvas = H("#F6F7F9"); Surface = H("#FFFFFF"); Sunk = H("#FAFBFC"); Hairline = H("#E7E9EE"); Border = H("#DCDFE5"); BorderStrong = H("#A9AFB9");
            Ink = H("#0F1115"); Secondary = H("#3F4654"); Muted = H("#5C6370"); Accent = H("#1F5EFF"); Disabled = H("#8A909B"); DisabledSurface = H("#F1F2F4");
            OnPrimary = H("#FFFFFF"); PrimaryHover = H("#2A2E36"); PrimaryPressed = H("#000000"); Tint = H("#EEF0F3"); PressedTint = H("#E4E7EC");
            Ok = H("#0F7A57"); OkTint = H("#E6F5EE"); Warn = H("#93560A"); WarnTint = H("#FDF2E1"); Error = H("#BE3220"); ErrorTint = H("#FDEBE8");
            Note = H("#F1F2F5"); TooltipBack = H("#0F1115"); TooltipText = H("#FFFFFF");
        }
        else
        {
            Canvas = H("#111214"); Surface = H("#18191C"); Sunk = H("#1D1F23"); Hairline = H("#2E3035"); Border = H("#2E3035"); BorderStrong = H("#50545C");
            Ink = H("#F2F3F5"); Secondary = H("#C4C8D0"); Muted = H("#A3A8B2"); Accent = H("#7C9CFF"); Disabled = H("#6F7480"); DisabledSurface = H("#1A1B1E");
            OnPrimary = H("#111214"); PrimaryHover = H("#D9DCE1"); PrimaryPressed = H("#BFC3CA"); Tint = H("#26282D"); PressedTint = H("#2E3036");
            Ok = H("#4CC38A"); OkTint = H("#17291F"); Warn = H("#F0B44C"); WarnTint = H("#2E2516"); Error = H("#F2685A"); ErrorTint = H("#2E1A18");
            Note = H("#1D1F23"); TooltipBack = H("#F2F3F5"); TooltipText = H("#111214");
        }
    }

    // ---- Fonts -------------------------------------------------------------
    static PrivateFontCollection fonts;
    static readonly Dictionary<string, Font> fontCache = new Dictionary<string, Font>();
    [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] static extern int AddFontResourceEx(string name, uint flags, IntPtr reserved);

    public static bool LoadFonts(string folder)
    {
        if (fonts != null) return true;
        if (!Directory.Exists(folder)) return false;
        string[] files = Directory.GetFiles(folder, "BeVietnamPro_*.ttf");
        if (files.Length == 0) return false;
        PrivateFontCollection collection = new PrivateFontCollection();
        foreach (string file in files)
        {
            AddFontResourceEx(file, 0x10, IntPtr.Zero); // FR_PRIVATE: native edit boxes resolve the face too.
            collection.AddFontFile(file);
        }
        fonts = collection;
        return true;
    }

    public static Font UiFont(float size, string weight)
    {
        string key = size.ToString(CultureInfo.InvariantCulture) + weight;
        Font cached;
        if (fontCache.TryGetValue(key, out cached)) return cached;
        Font font = null;
        if (fonts != null)
        {
            string name = weight == "semibold" ? "Be Vietnam Pro SemiBold" : weight == "medium" ? "Be Vietnam Pro Medium" : "Be Vietnam Pro";
            foreach (FontFamily family in fonts.Families)
                if (family.Name == name) { font = new Font(family, size, weight == "bold" ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Point); break; }
        }
        if (font == null) font = new Font("Segoe UI", size, weight == "regular" || weight == "medium" ? FontStyle.Regular : FontStyle.Bold);
        fontCache[key] = font;
        return font;
    }

    static Font MapFont(Font font)
    {
        if (font == null || font.Name == "Consolas" || font.Name.StartsWith("Be Vietnam")) return font;
        float size = font.SizeInPoints;
        if (size >= 13f) return UiFont(15f, "semibold");
        if (font.Bold) return UiFont(Math.Min(size, 9.5f), "semibold");
        if (font.Italic) return UiFont(Math.Min(size, 8.75f), "regular");
        return UiFont(Math.Min(size, 9.5f), "regular");
    }

    // ---- Shared state ------------------------------------------------------
    static readonly Dictionary<Control, string> roles = new Dictionary<Control, string>();
    static readonly Dictionary<Control, int> stepNumbers = new Dictionary<Control, int>();
    static readonly Dictionary<Control, string> stepTitles = new Dictionary<Control, string>();
    static readonly Dictionary<Control, Color> statusDots = new Dictionary<Control, Color>();
    static readonly HashSet<Control> hooked = new HashSet<Control>();
    static readonly HashSet<Control> hovered = new HashSet<Control>();
    static readonly HashSet<Control> pressed = new HashSet<Control>();
    static readonly HashSet<Control> mouseFocus = new HashSet<Control>();
    static readonly MethodInfo getState = typeof(Control).GetMethod("GetState", BindingFlags.Instance | BindingFlags.NonPublic, null, new Type[] { typeof(int) }, null);
    static bool remapping;

    public static void SetRole(Control control, string role) { roles[control] = role; control.Invalidate(); }
    public static string RoleOf(Control control) { string role; return roles.TryGetValue(control, out role) ? role : ""; }

    public static bool OwnVisible(Control control)
    {
        return getState == null ? control.Visible : (bool)getState.Invoke(control, new object[] { 2 });
    }

    public static Color BackOf(Control control)
    {
        for (Control item = control; item != null; item = item.Parent)
            if (item.BackColor.A == 255) return item.BackColor;
        return Surface;
    }

    static Color ParentBack(Control control) { return control.Parent != null ? BackOf(control.Parent) : Surface; }

    public static GraphicsPath Round(RectangleF r, float radius)
    {
        GraphicsPath path = new GraphicsPath();
        float d = Math.Min(radius * 2, Math.Min(r.Width, r.Height));
        if (d <= 0) { path.AddRectangle(r); return path; }
        path.AddArc(r.X, r.Y, d, d, 180, 90);
        path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }

    static void TrackPointer(Control c)
    {
        c.MouseEnter += delegate { hovered.Add(c); c.Invalidate(); };
        c.MouseLeave += delegate { hovered.Remove(c); pressed.Remove(c); c.Invalidate(); };
        c.MouseDown += delegate { pressed.Add(c); c.Invalidate(); };
        c.MouseUp += delegate { pressed.Remove(c); c.Invalidate(); };
        c.GotFocus += delegate { if (Control.MouseButtons != MouseButtons.None) mouseFocus.Add(c); else mouseFocus.Remove(c); c.Invalidate(); };
        c.LostFocus += delegate { mouseFocus.Remove(c); c.Invalidate(); };
        c.EnabledChanged += delegate { c.Invalidate(); };
        c.Disposed += delegate { roles.Remove(c); hooked.Remove(c); hovered.Remove(c); pressed.Remove(c); mouseFocus.Remove(c); stepNumbers.Remove(c); stepTitles.Remove(c); statusDots.Remove(c); };
    }

    static bool KeyboardFocus(Control c) { return c.Focused && !mouseFocus.Contains(c); }

    public static string SentenceCase(string text)
    {
        string trimmed = (text ?? "").Trim();
        if (trimmed.Length == 0) return trimmed;
        CultureInfo vi = new CultureInfo("vi-VN");
        string lower = trimmed.ToLower(vi);
        return char.ToUpper(lower[0], vi) + lower.Substring(1);
    }

    // Legacy literal colours set by tool code at run time map onto tokens.
    public static Color Remap(Color color)
    {
        int argb = color.ToArgb();
        Func<Color, bool> eq = delegate(Color other) { return other.ToArgb() == argb; };
        if (eq(Color.DarkGreen) || eq(Color.Green) || eq(Color.ForestGreen) || eq(Color.DarkBlue) || eq(Color.Navy)) return Secondary;
        if (eq(Color.DarkRed) || eq(Color.Red) || eq(Color.Firebrick) || eq(Color.FromArgb(198, 40, 40)) || eq(Color.FromArgb(197, 61, 69))) return Error;
        if (eq(Color.DarkOrange) || eq(Color.OrangeRed) || eq(Color.FromArgb(183, 110, 0))) return Warn;
        if (eq(Color.DimGray) || eq(Color.Gray) || eq(Color.DarkGray) || eq(Color.FromArgb(83, 101, 122)) || eq(Color.FromArgb(107, 119, 136))) return Muted;
        if (eq(Color.Black) || eq(SystemColors.ControlText) || eq(Color.FromArgb(23, 43, 66)) || eq(Color.White) || eq(Color.Gainsboro) || eq(Color.FromArgb(200, 200, 200))) return Ink;
        return color;
    }

    static void HookForeColor(Control c)
    {
        c.ForeColorChanged += delegate
        {
            if (remapping) return;
            Color mapped = Remap(c.ForeColor);
            if (mapped.ToArgb() == c.ForeColor.ToArgb()) return;
            remapping = true;
            try { c.ForeColor = mapped; } finally { remapping = false; }
        };
    }

    // ---- Buttons -----------------------------------------------------------
    static void StyleButton(Button b)
    {
        b.FlatStyle = FlatStyle.Flat;
        b.FlatAppearance.BorderSize = 0;
        b.UseVisualStyleBackColor = false;
        b.Cursor = Cursors.Hand;
        b.Font = UiFont(9.5f, "semibold");
        TrackPointer(b);
        b.Paint += PaintButton;
    }

    static void PaintButton(object sender, PaintEventArgs e)
    {
        Button b = (Button)sender;
        Graphics g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(ParentBack(b));
        string role = RoleOf(b);
        bool hover = hovered.Contains(b), down = pressed.Contains(b);
        Color fill, text, border;
        if (!b.Enabled) { fill = DisabledSurface; text = Disabled; border = Hairline; }
        else if (role == "primary") { fill = down ? PrimaryPressed : hover ? PrimaryHover : Ink; text = OnPrimary; border = fill; }
        else if (role == "danger") { fill = hover || down ? ErrorTint : Surface; text = Error; border = hover ? Error : Border; }
        else { fill = down ? PressedTint : hover ? Sunk : Surface; text = Ink; border = Border; }
        RectangleF r = new RectangleF(0.5f, 0.5f, b.Width - 1.5f, b.Height - 1.5f);
        using (GraphicsPath path = Round(r, 8))
        {
            using (SolidBrush brush = new SolidBrush(fill)) g.FillPath(brush, path);
            using (Pen pen = new Pen(border)) g.DrawPath(pen, path);
        }
        if (KeyboardFocus(b))
            using (GraphicsPath ring = Round(new RectangleF(1.5f, 1.5f, b.Width - 3.5f, b.Height - 3.5f), 7))
            using (Pen pen = new Pen(Accent, 2f)) g.DrawPath(pen, ring);
        Rectangle area = new Rectangle(10, 0, b.Width - 20, b.Height);
        TextRenderer.DrawText(g, b.Text, b.Font, area, text,
            TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
    }

    // ---- Check boxes and radio buttons -------------------------------------
    static void StyleCheck(ButtonBase c)
    {
        c.Cursor = Cursors.Hand;
        c.BackColor = Color.Transparent;
        TrackPointer(c);
        CheckBox box = c as CheckBox; if (box != null) box.CheckedChanged += delegate { c.Invalidate(); };
        RadioButton radio = c as RadioButton; if (radio != null) radio.CheckedChanged += delegate { c.Invalidate(); };
        // The drawn box and gap are wider than the native glyph, so size the control from the text.
        int needed = 24 + TextRenderer.MeasureText(c.Text, c.Font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPadding | TextFormatFlags.SingleLine).Width + 4;
        if (c.AutoSize) { c.AutoSize = false; c.Width = needed; }
        else if (needed > c.Width) c.Width = needed;
        c.TextChanged += delegate { if (!c.AutoSize) { int width = 24 + TextRenderer.MeasureText(c.Text, c.Font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPadding | TextFormatFlags.SingleLine).Width + 4; if (width > c.Width) c.Width = width; } };
        c.Paint += PaintCheck;
    }

    static void PaintCheck(object sender, PaintEventArgs e)
    {
        ButtonBase c = (ButtonBase)sender;
        Graphics g = e.Graphics;
        g.Clear(ParentBack(c));
        g.SmoothingMode = SmoothingMode.AntiAlias;
        bool isRadio = c is RadioButton;
        bool on = isRadio ? ((RadioButton)c).Checked : ((CheckBox)c).Checked;
        const int size = 16;
        float top = (c.Height - size) / 2f;
        RectangleF box = new RectangleF(1.5f, top + 0.5f, size - 2, size - 2);
        Color mark = c.Enabled ? Ink : Disabled;
        Color edge = !c.Enabled ? BorderStrong : on ? Ink : hovered.Contains(c) ? Ink : Muted;
        Color ground = c.Enabled ? Surface : DisabledSurface;
        if (isRadio)
        {
            using (SolidBrush brush = new SolidBrush(ground)) g.FillEllipse(brush, box);
            using (Pen pen = new Pen(edge, 1.3f)) g.DrawEllipse(pen, box);
            if (on) using (SolidBrush brush = new SolidBrush(mark)) g.FillEllipse(brush, RectangleF.Inflate(box, -4f, -4f));
        }
        else
        {
            using (GraphicsPath path = Round(box, 4))
            {
                using (SolidBrush brush = new SolidBrush(on ? mark : ground)) g.FillPath(brush, path);
                using (Pen pen = new Pen(on ? mark : edge, 1.3f)) g.DrawPath(pen, path);
            }
            if (on)
                using (Pen tick = new Pen(c.Enabled ? OnPrimary : Surface, 1.8f))
                {
                    tick.StartCap = LineCap.Round; tick.EndCap = LineCap.Round; tick.LineJoin = LineJoin.Round;
                    g.DrawLines(tick, new PointF[] { new PointF(box.X + 3.5f, box.Y + 7.2f), new PointF(box.X + 6f, box.Y + 9.8f), new PointF(box.X + 10.8f, box.Y + 4.2f) });
                }
        }
        if (KeyboardFocus(c))
            using (Pen ring = new Pen(Accent, 2f))
            {
                RectangleF focus = RectangleF.Inflate(box, 2.5f, 2.5f);
                if (isRadio) g.DrawEllipse(ring, focus); else using (GraphicsPath path = Round(focus, 6)) g.DrawPath(ring, path);
            }
        Rectangle text = new Rectangle(size + 8, 0, Math.Max(0, c.Width - size - 8), c.Height);
        TextRenderer.DrawText(g, c.Text, c.Font, text, c.Enabled ? c.ForeColor : Disabled,
            TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix | TextFormatFlags.EndEllipsis);
    }

    // ---- Labels ------------------------------------------------------------
    static TextFormatFlags AlignFlags(ContentAlignment align)
    {
        TextFormatFlags flags = TextFormatFlags.NoPrefix | TextFormatFlags.WordBreak;
        switch (align)
        {
            case ContentAlignment.TopCenter: case ContentAlignment.MiddleCenter: case ContentAlignment.BottomCenter: flags |= TextFormatFlags.HorizontalCenter; break;
            case ContentAlignment.TopRight: case ContentAlignment.MiddleRight: case ContentAlignment.BottomRight: flags |= TextFormatFlags.Right; break;
        }
        switch (align)
        {
            case ContentAlignment.MiddleLeft: case ContentAlignment.MiddleCenter: case ContentAlignment.MiddleRight: flags |= TextFormatFlags.VerticalCenter; break;
            case ContentAlignment.BottomLeft: case ContentAlignment.BottomCenter: case ContentAlignment.BottomRight: flags |= TextFormatFlags.Bottom; break;
        }
        return flags;
    }

    static void StyleLabel(Label label)
    {
        // Windows draws disabled labels embossed; draw them flat in the disabled token instead.
        label.EnabledChanged += delegate { label.Invalidate(); };
        label.Paint += delegate(object sender, PaintEventArgs e)
        {
            if (label.Enabled) return;
            e.Graphics.Clear(BackOf(label));
            Rectangle area = new Rectangle(label.Padding.Left, label.Padding.Top,
                label.ClientSize.Width - label.Padding.Horizontal, label.ClientSize.Height - label.Padding.Vertical);
            TextRenderer.DrawText(e.Graphics, label.Text, label.Font, area, Disabled, AlignFlags(label.TextAlign));
        };
    }

    public static void SetStatus(Label label, string state)
    {
        Color dot, text;
        switch (state)
        {
            case "Success": dot = Ok; text = Ok; break;
            case "Warning": dot = Warn; text = Warn; break;
            case "Error": dot = Error; text = Error; break;
            case "Stopped": dot = Muted; text = Secondary; break;
            case "Running": dot = Accent; text = Secondary; break;
            default: dot = Ok; text = Secondary; break;
        }
        statusDots[label] = dot;
        remapping = true;
        try { label.ForeColor = text; } finally { remapping = false; }
        label.Invalidate();
    }

    public static void StyleStatus(Label label)
    {
        label.Padding = new Padding(30, 0, 0, 0);
        label.TextAlign = ContentAlignment.MiddleLeft;
        label.Paint += delegate(object sender, PaintEventArgs e)
        {
            Color dot;
            if (!statusDots.TryGetValue(label, out dot)) dot = Ok;
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (SolidBrush brush = new SolidBrush(dot)) e.Graphics.FillEllipse(brush, 16, label.Height / 2f - 3, 6, 6);
        };
    }

    // ---- Steps (former group boxes) ----------------------------------------
    public static void StyleStep(GroupBox group, int number)
    {
        if (stepNumbers.ContainsKey(group)) return;
        string title = SentenceCase(group.Text);
        stepNumbers[group] = number;
        stepTitles[group] = title;
        group.AccessibleName = "Bước " + number + ": " + title;
        group.Text = "";
        foreach (Control child in group.Controls)
            if (!(child is HPNetHelpTip)) child.Top += StepShift;
        group.Height += StepShift;
        group.Margin = new Padding(0);
        group.Paint += PaintStep;
    }

    static void PaintStep(object sender, PaintEventArgs e)
    {
        GroupBox group = (GroupBox)sender;
        Graphics g = e.Graphics;
        g.Clear(BackOf(group));
        g.SmoothingMode = SmoothingMode.AntiAlias;
        int number = stepNumbers[group];
        if (number > 1) using (Pen line = new Pen(Hairline)) g.DrawLine(line, 20, 0, group.Width, 0);
        RectangleF circle = new RectangleF(20.5f, 18.5f, 23, 23);
        using (Pen pen = new Pen(BorderStrong, 1.2f)) g.DrawEllipse(pen, circle);
        TextRenderer.DrawText(g, number.ToString(CultureInfo.InvariantCulture), UiFont(9f, "semibold"),
            Rectangle.Round(circle), Secondary, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
        TextRenderer.DrawText(g, stepTitles[group], UiFont(11f, "semibold"), new Rectangle(54, 16, group.Width - 60, 28), Ink,
            TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.NoPrefix | TextFormatFlags.EndEllipsis);
    }

    // ---- Region panels -----------------------------------------------------
    static void PaintRegion(object sender, PaintEventArgs e)
    {
        Control panel = (Control)sender;
        string role = RoleOf(panel);
        using (Pen line = new Pen(Hairline))
        {
            if (role == "header") e.Graphics.DrawLine(line, 0, panel.Height - 1, panel.Width, panel.Height - 1);
            else if (role == "footer" || role == "actions") e.Graphics.DrawLine(line, 0, 0, panel.Width, 0);
            else if (role == "activity") e.Graphics.DrawLine(line, 0, 0, 0, panel.Height);
        }
    }

    static void StyleHeader(Control header)
    {
        List<Label> labels = new List<Label>();
        foreach (Control child in header.Controls) { Label label = child as Label; if (label != null) labels.Add(label); }
        labels.Sort(delegate(Label a, Label b) { return b.Font.SizeInPoints.CompareTo(a.Font.SizeInPoints); });
        int y = 16;
        for (int i = 0; i < labels.Count; i++)
        {
            Label label = labels[i];
            label.Font = i == 0 ? UiFont(15f, "semibold") : UiFont(9f, "regular");
            label.AutoSize = true;
            label.Location = new Point(24, y);
            remapping = true;
            try { label.ForeColor = i == 0 ? Ink : Muted; } finally { remapping = false; }
            y = label.Bottom + 2;
        }
        header.Height = Math.Max(header.Height, y + 14);
    }

    // ---- Text fields -------------------------------------------------------
    static void FrameField(TextBoxBase field)
    {
        Control parent = field.Parent;
        if (parent == null || parent is HPNetFieldFrame) return;
        bool multi = field.Multiline;
        HPNetFieldFrame frame = new HPNetFieldFrame(field);
        int height = multi ? field.Height : 32;
        frame.Bounds = new Rectangle(field.Left, field.Top - (multi ? 0 : (height - field.Height) / 2), field.Width, height);
        frame.Anchor = field.Anchor;
        frame.Dock = field.Dock;
        frame.Margin = field.Margin;
        frame.TabIndex = field.TabIndex;
        frame.Visible = OwnVisible(field);
        int index = parent.Controls.GetChildIndex(field);
        TableLayoutPanel table = parent as TableLayoutPanel;
        TableLayoutPanelCellPosition cell = table != null ? table.GetPositionFromControl(field) : new TableLayoutPanelCellPosition(0, 0);
        parent.Controls.Add(frame);
        parent.Controls.SetChildIndex(frame, index);
        if (table != null) table.SetCellPosition(frame, cell);
        TextBox single = field as TextBox;
        if (single != null) single.BorderStyle = BorderStyle.None; else field.BorderStyle = BorderStyle.None;
        field.Parent = frame;
        if (multi) { field.Dock = DockStyle.Fill; frame.Padding = new Padding(10, 7, 3, 6); }
        else
        {
            field.Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top;
            field.Location = new Point(10, Math.Max(0, (height - field.Height) / 2));
            field.Width = frame.Width - 20;
        }
        frame.Sync();
    }

    // ---- Combo boxes and grids ---------------------------------------------
    static void StyleCombo(ComboBox combo)
    {
        combo.FlatStyle = FlatStyle.Standard;
        combo.DrawMode = DrawMode.OwnerDrawFixed;
        combo.ItemHeight = Math.Max(combo.ItemHeight, 20);
        combo.BackColor = Surface;
        combo.ForeColor = Ink;
        combo.DrawItem += delegate(object sender, DrawItemEventArgs e)
        {
            bool edit = (e.State & DrawItemState.ComboBoxEdit) != 0;
            bool selected = (e.State & DrawItemState.Selected) != 0 && !edit;
            using (SolidBrush brush = new SolidBrush(selected ? Tint : combo.Enabled ? Surface : DisabledSurface)) e.Graphics.FillRectangle(brush, e.Bounds);
            if (e.Index < 0) return;
            Rectangle area = new Rectangle(e.Bounds.X + 6, e.Bounds.Y, e.Bounds.Width - 8, e.Bounds.Height);
            TextRenderer.DrawText(e.Graphics, combo.GetItemText(combo.Items[e.Index]), combo.Font, area, combo.Enabled ? Ink : Disabled,
                TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
        };
        combo.EnabledChanged += delegate { combo.BackColor = combo.Enabled ? Surface : DisabledSurface; combo.Invalidate(); };
    }

    static void StyleGrid(DataGridView grid)
    {
        grid.EnableHeadersVisualStyles = false;
        grid.BackgroundColor = Surface;
        grid.GridColor = Hairline;
        grid.BorderStyle = BorderStyle.None;
        grid.CellBorderStyle = DataGridViewCellBorderStyle.SingleHorizontal;
        grid.ColumnHeadersBorderStyle = DataGridViewHeaderBorderStyle.None;
        grid.ColumnHeadersHeight = 34;
        grid.RowTemplate.Height = 34;
        grid.ColumnHeadersDefaultCellStyle.BackColor = Canvas;
        grid.ColumnHeadersDefaultCellStyle.ForeColor = Muted;
        grid.ColumnHeadersDefaultCellStyle.Font = UiFont(9f, "semibold");
        grid.ColumnHeadersDefaultCellStyle.SelectionBackColor = Canvas;
        grid.DefaultCellStyle.BackColor = Surface;
        grid.DefaultCellStyle.ForeColor = Ink;
        grid.DefaultCellStyle.SelectionBackColor = Tint;
        grid.DefaultCellStyle.SelectionForeColor = Ink;
        grid.DefaultCellStyle.Padding = new Padding(6, 0, 6, 0);
        foreach (DataGridViewColumn column in grid.Columns)
        {
            DataGridViewButtonColumn button = column as DataGridViewButtonColumn;
            if (button != null) button.FlatStyle = FlatStyle.Flat;
        }
    }

    // ---- Windows dark chrome -----------------------------------------------
    [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)] static extern int SetWindowTheme(IntPtr hwnd, string app, string id);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);

    static void WhenCreated(Control control, Action<Control> action)
    {
        if (control.IsHandleCreated) action(control);
        control.HandleCreated += delegate { action(control); };
    }

    static void DarkChrome(Control control)
    {
        if (!Dark) return;
        Form form = control as Form;
        if (form != null)
        {
            WhenCreated(form, delegate(Control c) { int on = 1; if (DwmSetWindowAttribute(c.Handle, 20, ref on, 4) != 0) DwmSetWindowAttribute(c.Handle, 19, ref on, 4); });
            return;
        }
        string theme = control is ComboBox ? "DarkMode_CFD" : "DarkMode_Explorer";
        if (control is TextBoxBase || control is ComboBox || control is DataGridView || (control is ScrollableControl && ((ScrollableControl)control).AutoScroll))
            WhenCreated(control, delegate(Control c) { SetWindowTheme(c.Handle, theme, null); });
    }

    // ---- Apply -------------------------------------------------------------
    public static void Apply(Control root)
    {
        StyleTree(root);
        foreach (Control key in new List<Control>(stepNumbers.Keys))
        {
            GroupBox step = key as GroupBox;
            if (step != null && !step.IsDisposed) ReflowStep(step);
        }
        FitTips(root);
    }

    static void StyleTree(Control root)
    {
        if (hooked.Add(root)) Style(root);
        foreach (Control child in new List<Control>(Controls(root))) StyleTree(child);
    }

    static void FitTips(Control root)
    {
        foreach (Control child in new List<Control>(Controls(root)))
        {
            HPNetHelpTip tip = child as HPNetHelpTip;
            if (tip != null) tip.Fit(); else FitTips(child);
        }
    }

    static readonly Dictionary<Control, int> designedHeights = new Dictionary<Control, int>();

    // The wider face can wrap a hint onto more lines than the step was laid out for:
    // grow that label and push everything below it down, so nothing is clipped.
    public static void ReflowStep(GroupBox step)
    {
        foreach (Control child in new List<Control>(Controls(step)))
        {
            Label label = child as Label;
            if (label == null || label.AutoSize || label.Width <= 0) continue;
            if (!designedHeights.ContainsKey(label))
            {
                designedHeights[label] = label.Height;
                label.TextChanged += delegate { GrowLabel(step, label); };
                label.FontChanged += delegate { GrowLabel(step, label); };
            }
            GrowLabel(step, label);
        }
    }

    static void GrowLabel(GroupBox step, Label label)
    {
        if (label.Parent != step) return;
        Size measured = TextRenderer.MeasureText(label.Text, label.Font, new Size(Math.Max(1, label.Width - label.Padding.Horizontal), int.MaxValue),
                                                 TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
        int wanted = Math.Max(designedHeights[label], measured.Height + label.Padding.Vertical + 2);
        int delta = wanted - label.Height;
        if (delta == 0) return;
        int oldBottom = label.Bottom;
        step.SuspendLayout();
        foreach (Control other in Controls(step))
            if (other != label && !(other is HPNetHelpTip) && other.Top >= oldBottom - 2) other.Top += delta;
        label.Height = wanted;
        step.Height += delta;
        step.ResumeLayout();
    }

    static IEnumerable<Control> Controls(Control control)
    {
        Control[] list = new Control[control.Controls.Count];
        control.Controls.CopyTo(list, 0);
        return list;
    }

    static void Style(Control c)
    {
        if (c is HPNetHelpTip || c is HPNetProgressBar) return;
        c.Font = c is DateTimePicker ? new Font("Segoe UI", 9.75f) : MapFont(c.Font);
        HookForeColor(c);
        DarkChrome(c);
        string role = RoleOf(c);
        if (c is Form) { c.BackColor = Surface; c.ForeColor = Ink; }
        else if (c is GroupBox) { c.BackColor = Surface; c.ForeColor = Ink; c.Font = UiFont(9.5f, "regular"); } // Children inheriting the old bold title font read as body text.
        else if (c is Button) StyleButton((Button)c);
        else if (c is CheckBox || c is RadioButton) { c.ForeColor = Ink; StyleCheck((ButtonBase)c); }
        else if (c is Label)
        {
            Label label = (Label)c;
            if (role == "note") { label.BackColor = Note; label.ForeColor = Secondary; label.Padding = new Padding(12, 10, 12, 10); label.MaximumSize = new Size(label.Width, 0); label.AutoSize = true; }
            else
            {
                label.BackColor = Color.Transparent;
                label.ForeColor = System.Text.RegularExpressions.Regex.IsMatch(label.Name ?? "", "Hint|Sub|Preview|summary|format") ? Muted : Remap(label.ForeColor);
            }
            if (role != "status") StyleLabel(label);
        }
        else if (c is RichTextBox) { c.BackColor = Surface; c.ForeColor = Ink; ((RichTextBox)c).BorderStyle = BorderStyle.None; }
        else if (c is TextBoxBase) { c.ForeColor = Ink; FrameField((TextBoxBase)c); }
        else if (c is ComboBox) StyleCombo((ComboBox)c);
        else if (c is DataGridView) StyleGrid((DataGridView)c);
        else if (c is HPNetFieldFrame) ((HPNetFieldFrame)c).Sync();
        else if (c is Panel || c is TableLayoutPanel || c is FlowLayoutPanel)
        {
            c.BackColor = role == "activity" || role == "canvas" ? Canvas : Surface;
            if (role == "header") StyleHeader(c);
            if (role == "header" || role == "footer" || role == "actions" || role == "activity") c.Paint += PaintRegion;
        }
    }
}

// A field drawn as an 8px rounded box; the hosted text box sits inside without its native border.
public class HPNetFieldFrame : Panel
{
    public readonly TextBoxBase Field;

    public HPNetFieldFrame(TextBoxBase field)
    {
        Field = field;
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
        field.Enter += delegate { Invalidate(); };
        field.Leave += delegate { Invalidate(); };
        field.EnabledChanged += delegate { Sync(); };
        field.ReadOnlyChanged += delegate { Sync(); };
        field.VisibleChanged += delegate { Visible = HPNetUi.OwnVisible(field); };
        Cursor = Cursors.IBeam;
        MouseDown += delegate { if (Field.Enabled) Field.Focus(); };
    }

    public void Sync()
    {
        Color ground = Field.Enabled ? HPNetUi.Surface : HPNetUi.DisabledSurface;
        BackColor = ground;
        Field.BackColor = ground;
        Invalidate();
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        g.Clear(Parent != null ? HPNetUi.BackOf(Parent) : HPNetUi.Surface);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        bool focus = Field.ContainsFocus;
        RectangleF box = new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f);
        using (GraphicsPath path = HPNetUi.Round(box, 8))
        {
            using (SolidBrush brush = new SolidBrush(BackColor)) g.FillPath(brush, path);
            using (Pen pen = new Pen(focus ? HPNetUi.Accent : Field.Enabled ? HPNetUi.Border : HPNetUi.Hairline, focus ? 2f : 1f)) g.DrawPath(pen, path);
        }
    }
}

// Flat 6px progress track in ink; marquee animates a short segment.
public class HPNetProgressBar : ProgressBar
{
    readonly Timer timer = new Timer();
    int phase;

    public HPNetProgressBar()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        timer.Interval = 30;
        timer.Tick += delegate { if (Style == ProgressBarStyle.Marquee) { phase += 5; Invalidate(); } };
        timer.Start();
    }

    protected override void Dispose(bool disposing) { if (disposing) timer.Dispose(); base.Dispose(disposing); }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        g.Clear(Parent != null ? HPNetUi.BackOf(Parent) : HPNetUi.Surface);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        float h = Math.Min(Height, 6f);
        RectangleF track = new RectangleF(0, (Height - h) / 2f, Width - 1, h);
        using (GraphicsPath path = HPNetUi.Round(track, h / 2))
        {
            using (SolidBrush brush = new SolidBrush(HPNetUi.Hairline)) g.FillPath(brush, path);
            g.SetClip(path);
            RectangleF bar;
            if (Style == ProgressBarStyle.Marquee)
            {
                float w = Math.Max(40f, Width / 4f);
                float span = Width + w;
                bar = new RectangleF(phase % span - w, track.Y, w, h);
            }
            else
            {
                float range = Math.Max(1, Maximum - Minimum);
                bar = new RectangleF(0, track.Y, track.Width * (Value - Minimum) / range, h);
            }
            if (bar.Width > 0)
                using (GraphicsPath fill = HPNetUi.Round(bar, h / 2))
                using (SolidBrush brush = new SolidBrush(HPNetUi.Ink)) g.FillPath(brush, fill);
            g.ResetClip();
        }
    }
}

// Run log lines take a status colour from their tag, e.g. [LỖI] or [ĐÃ TẢI].
public static class HPNetLog
{
    public static Color LineColor(string line)
    {
        string text = (line ?? "").ToUpperInvariant();
        if (text.Contains("[LỖI") || text.Contains("[CHƯA HOÀN TẤT") || text.Contains("THẤT BẠI")) return HPNetUi.Error;
        if (text.Contains("[CẢNH BÁO") || text.Contains("[BỎ QUA") || text.Contains("[KHÔNG") || text.Contains("[THỬ LẠI") || text.Contains("[BỊ LỌC") || text.Contains("ĐÃ DỪNG")) return HPNetUi.Warn;
        if (text.Contains("[ĐÃ TẢI]") || text.Contains("[ĐÃ LƯU") || text.Contains("THÀNH CÔNG") || text.Contains("HOÀN TẤT") || text.Contains("[ĐÃ DUYỆT") || text.Contains("[ĐÃ UP")) return HPNetUi.Ok;
        return HPNetUi.Ink;
    }

    public static void Append(RichTextBox box, string line)
    {
        box.SelectionStart = box.TextLength;
        box.SelectionLength = 0;
        box.SelectionColor = LineColor(line);
        box.AppendText(line + Environment.NewLine);
        box.SelectionColor = box.ForeColor;
        box.SelectionStart = box.TextLength;
        box.ScrollToCaret();
    }

    public static void SetText(RichTextBox box, string text)
    {
        box.SuspendLayout();
        box.Clear();
        foreach (string line in (text ?? "").Replace("\r\n", "\n").Split('\n')) Append(box, line);
        box.ResumeLayout();
    }
}

// A "?" marker placed right after a field label; hover, click, Enter or Space explains the field.
public class HPNetHelpTip : Control
{
    static readonly Font BubbleFont = new Font("Segoe UI", 9f);
    static readonly ToolTip Bubble = CreateBubble();

    readonly Control anchor;
    bool hover;
    public string HelpText { get; private set; }

    public HPNetHelpTip(Control anchor, string text)
    {
        this.anchor = anchor;
        HelpText = text;
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.SupportsTransparentBackColor | ControlStyles.Selectable, true);
        BackColor = Color.Transparent;
        Size = new Size(16, 16);
        TabStop = true;
        Cursor = Cursors.Hand;
        string title = anchor.Text.Replace("\r", " ").Replace("\n", " ").Replace("*", "").Trim().TrimEnd(':').Trim();
        AccessibleName = "Giải thích: " + title;
        AccessibleDescription = text;
        AccessibleRole = AccessibleRole.PushButton;
        anchor.Parent.Controls.Add(this);
        TabIndex = anchor.Parent.Controls.Count; // After the fields, so the window never opens focused on a "?".
        Bubble.SetToolTip(this, text);
        EventHandler follow = delegate { Place(); };
        anchor.LocationChanged += follow; anchor.SizeChanged += follow; anchor.TextChanged += follow; anchor.FontChanged += follow;
        anchor.VisibleChanged += delegate { Visible = HPNetUi.OwnVisible(anchor); };
        Visible = HPNetUi.OwnVisible(anchor);
        Place();
    }

    // Shrink the label by at most 1pt so "label ?" still fits before the field on its row.
    public void Fit()
    {
        Label label = anchor as Label;
        if (label != null && label.Parent != null)
        {
            int lineHeight = TextRenderer.MeasureText("Ẩg", label.Font).Height;
            int right = int.MaxValue;
            foreach (Control sibling in label.Parent.Controls)
            {
                if (sibling == label || sibling is HPNetHelpTip || !HPNetUi.OwnVisible(sibling) || sibling.Left <= label.Left) continue;
                if (sibling.Top < label.Top + lineHeight && sibling.Bottom > label.Top) right = Math.Min(right, sibling.Left);
            }
            float size = label.Font.SizeInPoints;
            float floor = size - 1f;
            while (right != int.MaxValue && size > floor + 0.01f && label.Left + label.Padding.Left + FirstLineWidth(label) + 6 + Width + 2 > right)
            {
                size -= 0.25f;
                label.Font = HPNetUi.UiFont(size, "regular");
            }
        }
        Place();
    }

    static int FirstLineWidth(Control control)
    {
        string firstLine = control.Text.Replace("\r", "").Split('\n')[0];
        return TextRenderer.MeasureText(firstLine, control.Font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPadding | TextFormatFlags.SingleLine).Width;
    }

    void Place()
    {
        if (anchor.Parent == null) return;
        bool box = anchor is CheckBox || anchor is RadioButton;
        int textLeft = box ? 24 : anchor.Padding.Left;
        string firstLine = anchor.Text.Replace("\r", "").Split('\n')[0];
        int textWidth = TextRenderer.MeasureText(firstLine, anchor.Font, new Size(int.MaxValue, int.MaxValue),
                                                 TextFormatFlags.NoPadding | TextFormatFlags.SingleLine).Width;
        int x = anchor.Left + textLeft + textWidth + 6;
        int lineHeight = TextRenderer.MeasureText("Ẩg", anchor.Font).Height;
        Label label = anchor as Label;
        bool middle = box || (label != null && (label.TextAlign == ContentAlignment.MiddleLeft || label.TextAlign == ContentAlignment.MiddleCenter || label.TextAlign == ContentAlignment.MiddleRight));
        int y = middle ? anchor.Top + (anchor.Height - Height) / 2 : anchor.Top + anchor.Padding.Top + Math.Max(0, (lineHeight - Height) / 2);
        foreach (Control sibling in anchor.Parent.Controls)
        {
            // Never cover the field that follows a long label; tuck the marker just before it.
            if (sibling == anchor || sibling == this || sibling is HPNetHelpTip || !HPNetUi.OwnVisible(sibling)) continue;
            bool sameRow = sibling.Top < y + Height && sibling.Bottom > y;
            if (sameRow && sibling.Left > anchor.Left + textLeft && sibling.Left < x + Width + 2) x = sibling.Left - Width - 2;
        }
        Location = new Point(x, y);
        BringToFront();
    }

    static ToolTip CreateBubble()
    {
        ToolTip tip = new ToolTip();
        tip.AutoPopDelay = 30000; tip.InitialDelay = 250; tip.ReshowDelay = 100; tip.ShowAlways = true; tip.OwnerDraw = true;
        tip.Popup += delegate(object sender, PopupEventArgs e)
        {
            string text = tip.GetToolTip(e.AssociatedControl);
            Size size = TextRenderer.MeasureText(text, BubbleFont, new Size(360, int.MaxValue), TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
            e.ToolTipSize = new Size(size.Width + 24, size.Height + 18);
        };
        tip.Draw += delegate(object sender, DrawToolTipEventArgs e)
        {
            using (SolidBrush back = new SolidBrush(HPNetUi.TooltipBack)) e.Graphics.FillRectangle(back, e.Bounds);
            Rectangle inner = new Rectangle(e.Bounds.X + 12, e.Bounds.Y + 9, e.Bounds.Width - 24, e.Bounds.Height - 18);
            TextRenderer.DrawText(e.Graphics, e.ToolTipText, BubbleFont, inner, HPNetUi.TooltipText, TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
        };
        return tip;
    }

    void ShowBubble() { Bubble.Show(HelpText, this, 0, Height + 4, 30000); }

    protected override bool IsInputKey(Keys keyData) { return keyData == Keys.Enter || keyData == Keys.Space || base.IsInputKey(keyData); }
    protected override void OnClick(EventArgs e) { Focus(); ShowBubble(); base.OnClick(e); }
    protected override void OnKeyDown(KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Enter || e.KeyCode == Keys.Space) { ShowBubble(); e.Handled = true; }
        else if (e.KeyCode == Keys.Escape) { Bubble.Hide(this); e.Handled = true; }
        base.OnKeyDown(e);
    }
    protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnGotFocus(EventArgs e) { Invalidate(); base.OnGotFocus(e); }
    protected override void OnLostFocus(EventArgs e) { Bubble.Hide(this); Invalidate(); base.OnLostFocus(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        Color color = hover || Focused ? HPNetUi.Ink : HPNetUi.Muted;
        RectangleF circle = new RectangleF(1f, 1f, Width - 2.5f, Height - 2.5f);
        using (Pen pen = new Pen(Focused ? HPNetUi.Accent : color, Focused ? 2f : 1.2f)) g.DrawEllipse(pen, circle);
        TextRenderer.DrawText(g, "?", HPNetUi.UiFont(7f, "semibold"), new Rectangle(0, 0, Width, Height), color,
                              TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
    }
}
'@
}

function Test-HPNetDarkMode {
    # The launcher passes its own Light/Dark choice; only fall back to Windows when started alone.
    if ([string]::Equals($env:HPNET_THEME, 'dark', [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
    if ([string]::Equals($env:HPNET_THEME, 'light', [System.StringComparison]::OrdinalIgnoreCase)) { return $false }
    try {
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\Microsoft\Windows\CurrentVersion\Themes\Personalize')
        $dark = $null -ne $key -and 0 -eq [int]$key.GetValue('AppsUseLightTheme', 1)
        if ($key) { $key.Dispose() }
        return $dark
    } catch { return $false }
}

[HPNetUi]::SetPalette((Test-HPNetDarkMode))
[void][HPNetUi]::LoadFonts((Join-Path (Split-Path -Parent $PSScriptRoot) 'launcher_ui\fonts'))

function ConvertTo-HPNetHelpKey([string]$Text) {
    return ((($Text -replace '\*', ' ') -replace '\s+', ' ').Trim().TrimEnd(':', ' ')).ToLowerInvariant()
}

function Add-HPNetHelpTip {
    # Anchor is a Label, CheckBox or RadioButton already placed in its parent.
    param([Parameter(Mandatory=$true)]$Anchor, [Parameter(Mandatory=$true)][string]$Text)
    return New-Object HPNetHelpTip -ArgumentList $Anchor, $Text
}

function Install-HPNetHelpTips {
    # Attach a "?" after every label whose visible text matches a key; returns the keys that were found.
    param([Parameter(Mandatory=$true)]$Root, [Parameter(Mandatory=$true)][System.Collections.IDictionary]$Tips)
    $wanted = @{}
    foreach ($key in $Tips.Keys) { $wanted[(ConvertTo-HPNetHelpKey $key)] = $key }
    $anchors = New-Object System.Collections.Generic.List[object]
    $pending = New-Object System.Collections.Generic.Queue[object]; $pending.Enqueue($Root)
    while ($pending.Count) {
        $control = $pending.Dequeue()
        foreach ($child in $control.Controls) { $pending.Enqueue($child) }
        if ($control -is [System.Windows.Forms.Label] -or $control -is [System.Windows.Forms.CheckBox] -or $control -is [System.Windows.Forms.RadioButton]) { $anchors.Add($control) }
    }
    $matched = New-Object System.Collections.Generic.List[string]
    foreach ($anchor in $anchors) {
        $key = $wanted[(ConvertTo-HPNetHelpKey $anchor.Text)]
        if ($key -and $anchor.Parent) { [void](Add-HPNetHelpTip $anchor $Tips[$key]); $matched.Add($key) }
    }
    return ,$matched
}

function Set-HPNetButtonRole {
    # primary: the next action (ink); danger: stop/destructive (red text); secondary: everything else.
    param([Parameter(Mandatory=$true)]$Button, [ValidateSet('primary','secondary','danger')][string]$Role)
    [HPNetUi]::SetRole($Button, $Role)
}

function New-HPNetLogBox {
    $box = New-Object System.Windows.Forms.RichTextBox
    $box.ReadOnly = $true; $box.Multiline = $true; $box.ScrollBars = 'Vertical'; $box.DetectUrls = $false; $box.HideSelection = $false
    $box.BorderStyle = 'None'; $box.Font = New-Object System.Drawing.Font('Consolas', 9)
    return $box
}

function Add-HPNetLogLine { param($Box, [string]$Line) [HPNetLog]::Append($Box, $Line) }
function Set-HPNetLogText { param($Box, [string]$Text) [HPNetLog]::SetText($Box, $Text) }

function Set-HPNetWindowIdentity {
    param(
        [Parameter(Mandatory=$true)][System.Windows.Forms.Form]$Form,
        [Parameter(Mandatory=$true)][string]$ToolRoot,
        [Parameter(Mandatory=$true)][string]$AppId
    )
    $iconPath = Join-Path (Split-Path -Parent $ToolRoot) 'app_icon.ico'
    if (-not (Test-Path -LiteralPath $iconPath -PathType Leaf)) { throw "Không tìm thấy icon ứng dụng: $iconPath" }
    $icon = New-Object System.Drawing.Icon($iconPath)
    $Form.Icon = $icon
    $Form.AutoScaleMode = [System.Windows.Forms.AutoScaleMode]::Dpi
    $Form.Add_Disposed({ $icon.Dispose() }.GetNewClosure())
    $result = [HPNetWindowsIdentity]::SetCurrentProcessExplicitAppUserModelID($AppId)
    if ($result -ne 0) { throw "Không cấu hình được AppUserModelID (HRESULT $result)." }
}

function Set-HPNetProgressRunning {
    param($ProgressBar, $ProgressLabel, [string]$Text = 'Đang xử lý…')
    if ($ProgressBar) { $ProgressBar.Style = 'Marquee'; $ProgressBar.MarqueeAnimationSpeed = 25 }
    if ($ProgressLabel) { $ProgressLabel.Text = $Text }
}

function Update-HPNetProgressFromLine {
    param($ProgressBar, $ProgressLabel, [string]$Line)
    if (-not $ProgressBar -or [string]::IsNullOrWhiteSpace($Line)) { return }
    $match = [regex]::Match($Line, '(?:\(|Đã kiểm tra\s+)(\d+)\s*/\s*(\d+)')
    if (-not $match.Success) { return }
    $current = [int]$match.Groups[1].Value
    $total = [int]$match.Groups[2].Value
    if ($total -le 0) { return }
    $ProgressBar.Style = 'Continuous'
    $ProgressBar.Minimum = 0
    $ProgressBar.Maximum = $total
    $ProgressBar.Value = [Math]::Min($current, $total)
    if ($ProgressLabel) { $ProgressLabel.Text = "Đang xử lý: $current/$total" }
}

function Set-HPNetProgressCompleted {
    param($ProgressBar, $ProgressLabel, [string]$Text = 'Hoàn tất')
    if ($ProgressBar) {
        $ProgressBar.Style = 'Continuous'
        if ($ProgressBar.Maximum -lt 1) { $ProgressBar.Maximum = 1 }
        $ProgressBar.Value = $ProgressBar.Maximum
    }
    if ($ProgressLabel) { $ProgressLabel.Text = $Text }
}

function Set-HPNetProgressStopped {
    param($ProgressBar, $ProgressLabel, [string]$Text = 'Đã dừng')
    if ($ProgressBar) { $ProgressBar.Style = 'Continuous' }
    if ($ProgressLabel) { $ProgressLabel.Text = $Text }
}

function New-HPNetSplitWorkspace {
    # Left: numbered steps (one per group box) above a fixed action bar. Right: progress and run log.
    param(
        [Parameter(Mandatory=$true)]$MainPanel,
        [Parameter(Mandatory=$true)][object[]]$InputControls,
        [Parameter(Mandatory=$true)]$ProgressPanel,
        [Parameter(Mandatory=$true)]$LogLabel,
        [Parameter(Mandatory=$true)]$StatusBox,
        $ActionBar,
        [string]$ActivityTitle = 'Hoạt động',
        [string]$ActivityHint = 'Tiến độ và thông báo của phiên chạy hiện tại.'
    )
    $MainPanel.Controls.Clear()
    $MainPanel.Padding = New-Object System.Windows.Forms.Padding(0)
    $workspace = New-Object System.Windows.Forms.TableLayoutPanel
    $workspace.Dock = 'Fill'; $workspace.ColumnCount = 2; $workspace.RowCount = 1; $workspace.Margin = New-Object System.Windows.Forms.Padding(0)
    [void]$workspace.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle([System.Windows.Forms.SizeType]::Percent, 64)))
    [void]$workspace.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle([System.Windows.Forms.SizeType]::Percent, 36)))
    [void]$workspace.RowStyles.Add((New-Object System.Windows.Forms.RowStyle([System.Windows.Forms.SizeType]::Percent, 100)))

    $inputPanel = New-Object System.Windows.Forms.FlowLayoutPanel
    $inputPanel.Dock = 'Fill'; $inputPanel.FlowDirection = 'TopDown'; $inputPanel.WrapContents = $false; $inputPanel.AutoScroll = $true
    $inputPanel.Margin = New-Object System.Windows.Forms.Padding(0)
    $inputPanel.Padding = New-Object System.Windows.Forms.Padding(4, 4, 12, 16)
    $step = 0
    foreach ($control in @($InputControls | Where-Object { $null -ne $_ })) {
        if ($control -is [System.Windows.Forms.GroupBox]) { $step++; [HPNetUi]::StyleStep($control, $step) }
        else { $control.Margin = New-Object System.Windows.Forms.Padding(20, 4, 0, 12) }
        $inputPanel.Controls.Add($control)
    }

    $leftColumn = $inputPanel
    if ($ActionBar) {
        $buttons = @($ActionBar.Controls | Where-Object { $_ -is [System.Windows.Forms.Button] } | Sort-Object Left)
        $ActionBar.Controls.Clear()
        $ActionBar.Dock = 'Fill'; $ActionBar.Margin = New-Object System.Windows.Forms.Padding(0)
        $ActionBar.Padding = New-Object System.Windows.Forms.Padding(24, 14, 24, 14)
        [HPNetUi]::SetRole($ActionBar, 'actions')
        $bar = New-Object System.Windows.Forms.TableLayoutPanel
        $bar.Dock = 'Fill'; $bar.ColumnCount = 2; $bar.RowCount = 1; $bar.Margin = New-Object System.Windows.Forms.Padding(0)
        [void]$bar.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle([System.Windows.Forms.SizeType]::Percent, 100)))
        [void]$bar.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle([System.Windows.Forms.SizeType]::AutoSize)))
        $leading = New-Object System.Windows.Forms.FlowLayoutPanel; $leading.Dock = 'Fill'; $leading.WrapContents = $false; $leading.Margin = New-Object System.Windows.Forms.Padding(0)
        $trailing = New-Object System.Windows.Forms.FlowLayoutPanel; $trailing.AutoSize = $true; $trailing.WrapContents = $false; $trailing.Margin = New-Object System.Windows.Forms.Padding(0)
        foreach ($button in $buttons) {
            $button.AutoSize = $true; $button.AutoSizeMode = 'GrowAndShrink'
            $button.MinimumSize = New-Object System.Drawing.Size(96, 40); $button.Height = 40
            $button.Padding = New-Object System.Windows.Forms.Padding(14, 0, 14, 0)
            $button.Margin = New-Object System.Windows.Forms.Padding(0, 0, 8, 0)
            if ([HPNetUi]::RoleOf($button) -eq 'danger') { $button.Margin = New-Object System.Windows.Forms.Padding(0); $trailing.Controls.Add($button) } else { $leading.Controls.Add($button) }
        }
        $bar.Controls.Add($leading, 0, 0); $bar.Controls.Add($trailing, 1, 0)
        $ActionBar.Controls.Add($bar)
        $leftColumn = New-Object System.Windows.Forms.TableLayoutPanel
        $leftColumn.Dock = 'Fill'; $leftColumn.ColumnCount = 1; $leftColumn.RowCount = 2; $leftColumn.Margin = New-Object System.Windows.Forms.Padding(0)
        [void]$leftColumn.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle([System.Windows.Forms.SizeType]::Percent, 100)))
        [void]$leftColumn.RowStyles.Add((New-Object System.Windows.Forms.RowStyle([System.Windows.Forms.SizeType]::Percent, 100)))
        [void]$leftColumn.RowStyles.Add((New-Object System.Windows.Forms.RowStyle([System.Windows.Forms.SizeType]::Absolute, 70)))
        $leftColumn.Controls.Add($inputPanel, 0, 0); $leftColumn.Controls.Add($ActionBar, 0, 1)
    }

    $activityPanel = New-Object System.Windows.Forms.TableLayoutPanel
    $activityPanel.Dock = 'Fill'; $activityPanel.ColumnCount = 1; $activityPanel.RowCount = 5; $activityPanel.Margin = New-Object System.Windows.Forms.Padding(0)
    $activityPanel.Padding = New-Object System.Windows.Forms.Padding(24, 20, 24, 20)
    [HPNetUi]::SetRole($activityPanel, 'activity')
    [void]$activityPanel.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle([System.Windows.Forms.SizeType]::Percent, 100)))
    foreach ($height in @(30, 40, 58, 30)) {
        [void]$activityPanel.RowStyles.Add((New-Object System.Windows.Forms.RowStyle([System.Windows.Forms.SizeType]::Absolute, $height)))
    }
    [void]$activityPanel.RowStyles.Add((New-Object System.Windows.Forms.RowStyle([System.Windows.Forms.SizeType]::Percent, 100)))

    $activityTitleLabel = New-Object System.Windows.Forms.Label
    $activityTitleLabel.Text = [HPNetUi]::SentenceCase($ActivityTitle); $activityTitleLabel.Dock = 'Fill'
    $activityTitleLabel.Font = [HPNetUi]::UiFont(11, 'semibold'); $activityTitleLabel.TextAlign = 'MiddleLeft'
    $activityHintLabel = New-Object System.Windows.Forms.Label
    $activityHintLabel.Text = $ActivityHint; $activityHintLabel.Dock = 'Fill'; $activityHintLabel.AutoEllipsis = $true
    $activityHintLabel.Font = [HPNetUi]::UiFont(8.75, 'regular'); $activityHintLabel.Name = 'activityHint'

    $ProgressPanel.Dock = 'Fill'; $ProgressPanel.Margin = New-Object System.Windows.Forms.Padding(0, 6, 0, 6)
    [HPNetUi]::SetRole($ProgressPanel, 'canvas')
    $progressLabel = @($ProgressPanel.Controls | Where-Object { $_ -is [System.Windows.Forms.Label] }) | Select-Object -First 1
    $progressBar = @($ProgressPanel.Controls | Where-Object { $_ -is [System.Windows.Forms.ProgressBar] }) | Select-Object -First 1
    if ($progressLabel) { $progressLabel.Dock = 'Top'; $progressLabel.Height = 24; $progressLabel.Font = [HPNetUi]::UiFont(9.5, 'medium') }
    if ($progressBar) { $progressBar.Dock = 'Bottom'; $progressBar.Height = 12; $progressBar.Margin = New-Object System.Windows.Forms.Padding(0) }
    $LogLabel.Dock = 'Fill'; $LogLabel.Text = 'Nhật ký phiên chạy'; $LogLabel.AutoSize = $false
    $LogLabel.Margin = New-Object System.Windows.Forms.Padding(0); $LogLabel.TextAlign = 'BottomLeft'; $LogLabel.Font = [HPNetUi]::UiFont(9, 'semibold')
    $LogLabel.Name = 'logHint'
    $StatusBox.Dock = 'Fill'; $StatusBox.Margin = New-Object System.Windows.Forms.Padding(0)
    $logFrame = New-Object HPNetFieldFrame -ArgumentList $StatusBox
    $logFrame.Dock = 'Fill'; $logFrame.Margin = New-Object System.Windows.Forms.Padding(0, 6, 0, 0); $logFrame.Padding = New-Object System.Windows.Forms.Padding(12, 10, 4, 10)
    $logFrame.Controls.Add($StatusBox)

    $activityPanel.Controls.Add($activityTitleLabel, 0, 0)
    $activityPanel.Controls.Add($activityHintLabel, 0, 1)
    $activityPanel.Controls.Add($ProgressPanel, 0, 2)
    $activityPanel.Controls.Add($LogLabel, 0, 3)
    $activityPanel.Controls.Add($logFrame, 0, 4)
    $workspace.Controls.Add($leftColumn, 0, 0)
    $workspace.Controls.Add($activityPanel, 1, 0)
    $MainPanel.Controls.Add($workspace)
    return @{ Workspace = $workspace; InputPanel = $inputPanel; ActivityPanel = $activityPanel; ActivityTitle = $activityTitleLabel }
}

function New-HPNetFooter {
    param([Parameter(Mandatory=$true)]$Form, [string]$Text = 'Sẵn sàng thực hiện')
    $footer = New-Object System.Windows.Forms.Panel
    $footer.Dock = 'Bottom'; $footer.Height = 32
    [HPNetUi]::SetRole($footer, 'footer')
    $label = New-Object System.Windows.Forms.Label
    $label.Dock = 'Fill'; $label.Text = $Text; $label.Font = [HPNetUi]::UiFont(8.75, 'regular')
    [HPNetUi]::SetRole($label, 'status'); [HPNetUi]::StyleStatus($label); [HPNetUi]::SetStatus($label, 'Ready')
    $footer.Controls.Add($label)
    $Form.Controls.Add($footer)
    return $label
}

function Set-HPNetFooterState {
    param($Label, [string]$Text, [ValidateSet('Ready','Running','Success','Warning','Error','Stopped')][string]$State = 'Ready')
    if (-not $Label) { return }
    $Label.Text = $Text
    [HPNetUi]::SetStatus($Label, $State)
}

function Set-HPNetWinFormsTheme {
    param([Parameter(Mandatory=$true)]$Form)
    foreach ($control in $Form.Controls) {
        if ($control -is [System.Windows.Forms.Panel] -and $control.Dock -eq 'Top' -and -not [HPNetUi]::RoleOf($control)) { [HPNetUi]::SetRole($control, 'header') }
    }
    [HPNetUi]::Apply($Form)
}
