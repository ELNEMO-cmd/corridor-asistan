# Runs INSIDE Windows in the user's session, started by misafir.py as the task "CorridorAsistan" and left waiting for orders:
# istek-ID.json in its own folder, answered in cevap-ID.txt. It ends by itself after ten quiet minutes.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$mutex = [Threading.Mutex]::new($false, 'Local\corridor-asistan-' + (Split-Path -Leaf $here))
try { if (-not $mutex.WaitOne(0)) { exit } } catch [Threading.AbandonedMutexException] { }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public class CA {
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
[DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int how);
[DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
[DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, IntPtr p);
[DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
[DllImport("user32.dll")] static extern bool AttachThreadInput(uint a, uint b, bool on);
[StructLayout(LayoutKind.Sequential)] struct KEY { public ushort vk, scan; public uint flags, time; public UIntPtr extra; }
[StructLayout(LayoutKind.Sequential)] struct MOUSE { public int x, y; public uint data, flags, time; public UIntPtr extra; }
[StructLayout(LayoutKind.Explicit)] struct ANY { [FieldOffset(0)] public KEY key; [FieldOffset(0)] public MOUSE mouse; }
[StructLayout(LayoutKind.Sequential)] struct INPUT { public uint type; public ANY data; }
[DllImport("user32.dll", SetLastError=true)] static extern uint SendInput(uint n, INPUT[] i, int size);
static void Send(params INPUT[] all) { if (SendInput((uint)all.Length, all, Marshal.SizeOf(typeof(INPUT))) != all.Length) throw new Exception("girdi reddedildi"); }
static INPUT Key(ushort vk, ushort scan, uint flags) { INPUT i = new INPUT(); i.type = 1; i.data.key.vk = vk; i.data.key.scan = scan; i.data.key.flags = flags; return i; }
public static void Press(ushort vk, bool ctrl) {
  if (ctrl) Send(Key(17,0,0), Key(vk,0,0), Key(vk,0,2), Key(17,0,2)); else Send(Key(vk,0,0), Key(vk,0,2));
}
public static void Type(string text) {
  INPUT[] batch = new INPUT[2 * text.Length];
  int i = 0;
  foreach (char c in text) {
    batch[i++] = Key(0, c, 4);  // KEYEVENTF_UNICODE, including line breaks and tabs
    batch[i++] = Key(0, c, 6);
  }
  Send(batch);
}
public static void Chord(ushort[] mods, ushort vk) {
  try { foreach (ushort m in mods) Send(Key(m,0,0)); Send(Key(vk,0,0)); System.Threading.Thread.Sleep(20); Send(Key(vk,0,2)); }
  finally { for (int i = mods.Length - 1; i >= 0; i--) Send(Key(mods[i],0,2)); }
}
public static void Click(int x, int y) {
  if (!SetCursorPos(x, y)) throw new Exception("fare reddedildi");
  INPUT d = new INPUT(); d.data.mouse.flags = 2; INPUT u = new INPUT(); u.data.mouse.flags = 4; Send(d, u);
}
[DllImport("user32.dll")] static extern int GetSystemMetrics(int i);
static void Button(uint flags, int data) { INPUT m = new INPUT(); m.data.mouse.flags = flags; m.data.mouse.data = unchecked((uint)data); Send(m); }
static void To(double fx, double fy) {
  int w = GetSystemMetrics(0), h = GetSystemMetrics(1);
  if (!SetCursorPos(Math.Max(0, Math.Min(w-1, (int)(fx*w))), Math.Max(0, Math.Min(h-1, (int)(fy*h))))) throw new Exception("fare reddedildi");
  Button(1, 0);                                       // a move of nothing, so that programs hear of the new place
  System.Threading.Thread.Sleep(15);
}
// Places are parts of the screen, 0 to 1.
public static void Mouse(string what, double x, double y, double x2, double y2, int amount, string button) {
  uint down = button == "right" ? 8u : button == "middle" ? 32u : 2u;
  To(x, y); System.Threading.Thread.Sleep(40);
  if (what == "drag") {
    Button(down, 0);
    try { System.Threading.Thread.Sleep(60); for (int i = 1; i <= 15; i++) To(x+(x2-x)*i/15, y+(y2-y)*i/15); System.Threading.Thread.Sleep(80); }
    finally { Button(down*2, 0); }
  } else if (what == "scroll") { for (int left = Math.Abs(amount); left > 0; left -= 30) { Button(0x800, amount > 0 ? -120 : 120); System.Threading.Thread.Sleep(15); } }
  else if (what != "move") for (int i = 0; i < (what == "double" ? 2 : 1); i++) { Button(down, 0); System.Threading.Thread.Sleep(40); Button(down*2, 0); System.Threading.Thread.Sleep(80); }
}
// Classic controls (file dialogs) reach this program without their patterns; their own messages do.
[DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, string l, uint f, uint ms, out IntPtr r);
[DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, StringBuilder l, uint f, uint ms, out IntPtr r);
[DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
[DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
public static bool Secret(IntPtr h) { return (GetWindowLong(h, -16) & 0x20) != 0; }
public static string Text(IntPtr h) { StringBuilder s = new StringBuilder(16001); IntPtr r; SendMessageTimeout(h, 13, (IntPtr)s.Capacity, s, 2, 1500, out r); return s.ToString(); }
public static void Text(IntPtr h, string t) { IntPtr r; SendMessageTimeout(h, 12, IntPtr.Zero, t, 2, 1500, out r); }
public static void Push(IntPtr h) { PostMessage(h, 0xF5, IntPtr.Zero, IntPtr.Zero); }
public static bool Front(IntPtr h) {
  if (IsIconic(h)) ShowWindow(h, 9);
  for (int i = 0; i < 8 && !IsFront(h); i++) {
    uint other = GetWindowThreadProcessId(GetForegroundWindow(), IntPtr.Zero), mine = GetCurrentThreadId();
    AttachThreadInput(mine, other, true); SetForegroundWindow(h); AttachThreadInput(mine, other, false);
    System.Threading.Thread.Sleep(80);
  }
  return IsFront(h);
}
[DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint what);
// A question of the window (a save dialog) in front counts as the window: nothing else of it could be.
public static bool IsFront(IntPtr h) { IntPtr f = GetForegroundWindow(); return f == h || GetAncestor(f, 3) == h; }}
"@
[CA]::SetProcessDPIAware() | Out-Null
$AE = [Windows.Automation.AutomationElement]; $Yes = [Windows.Automation.Condition]::TrueCondition
$VP = [Windows.Automation.ValuePattern]::Pattern; $TP = [Windows.Automation.TextPattern]::Pattern
$PRESS = 'Button SplitButton CheckBox RadioButton MenuItem TabItem Hyperlink ListItem ComboBox DataItem TreeItem'.Split(' ')
$WRITE = 'Edit Document ComboBox'.Split(' ')
$SPOKEN = @{ 'hesap makinesi'='calculator'; 'not defteri'='notepad'; 'metin duzenleyici'='notepad'; 'dosyalar'='file explorer'; 'dosya gezgini'='file explorer'; 'dosya yoneticisi'='file explorer'
  'ayarlar'='settings'; 'tarayici'='google chrome'; 'chrome'='google chrome'; 'edge'='microsoft edge'; 'ucbirim'='terminal'; 'komut satiri'='command prompt'; 'gorev yoneticisi'='task manager'
  'msedge'='microsoft edge'; 'explorer'='file explorer'; 'takvim'='calendar'; 'saat'='clock'; 'ekran alintisi araci'='snipping tool'; 'denetim masasi'='control panel'; 'fotograflar'='photos'; 'kamera'='camera'; 'magaza'='microsoft store' }

function Fail($text) { throw [InvalidOperationException]::new('HATA: ' + $text) }
function Fold($s) {
  $s = ([string]$s -replace '[\u200b-\u200f\u202a-\u202e\ufeff]', '').Replace('İ', 'i').Replace('I', 'i').ToLowerInvariant()
  foreach ($p in 'çc', 'ğg', 'ıi', 'öo', 'şs', 'üu') { $s = $s.Replace($p[0], $p[1]) }
  (([regex]::Matches($s, '\w+|[^\w\s]') | ForEach-Object Value) -join ' ')
}
function Short($s, $n) { $s = (([string]$s) -replace '[\u200b-\u200f\u202a-\u202e\ufeff]', '' -replace '\s+', ' ').Trim(); if ($s.Length -gt $n) { $s.Substring(0, $n) } else { $s } }

function Windows-Now([switch]$shell) {
  $front = [CA]::GetForegroundWindow(); $list = @()
  foreach ($w in $AE::RootElement.FindAll('Children', $Yes)) {
    try {
      $c = $w.Current; $class = $c.ClassName
      $part = $class -in 'Shell_TrayWnd', 'Progman'
      if (($part -ne [bool]$shell) -or (-not $c.Name -and -not $part)) { continue }
      if ($class -in 'WorkerW', 'Shell_SecondaryTrayWnd', 'Xaml_WindowedPopupClass', 'tooltips_class32' -or $c.Name -in 'Windows Input Experience') { continue }
      if ($c.ControlType.ProgrammaticName -notmatch 'Window|Pane|Menu') { continue }
      $name = if ($class -eq 'Shell_TrayWnd') { 'görev çubuğu' } elseif ($class -eq 'Progman') { 'masaüstü' } else { Short $c.Name 120 }
      $list += [pscustomobject]@{ el = $w; name = $name; handle = [IntPtr]$c.NativeWindowHandle; pid = $c.ProcessId; front = ([IntPtr]$c.NativeWindowHandle -eq $front) }
    } catch { }
  }
  @($list | Where-Object front) + @($list | Where-Object { -not $_.front })
}
function Program($id) { try { (Get-Process -Id $id).ProcessName } catch { '?' } }
function Listing {
  $all = @(Windows-Now)
  "Windows'un içindeki pencereler:`n" + $(if ($all) { ($all | ForEach-Object { "- $($_.name) [$(Program $_.pid)]" + $(if ($_.front) { ' · önde' }) }) -join "`n" } else { '- yok' })
}
function Target($wanted) {
  $all = @(Windows-Now)
  if (-not $wanted) {
    if (-not $all) { Fail "Windows'ta açık pencere yok. ac ile bir uygulama aç." }
    $last = @($all | Where-Object { $_.handle -eq $script:used.handle -and ([DateTime]::UtcNow - $script:used.time).TotalMinutes -lt 5 })[0]
    if ($last) { return $last }; return $all[0]
  }
  $f = Fold $wanted
  $choices = @($all) + @(Windows-Now -shell)
  $hit = @($choices | Where-Object { (Fold $_.name) -eq $f })
  if (-not $hit) { $hit = @($choices | Where-Object { (Fold ($_.name + ' ' + (Program $_.pid))).Contains($f) }) }
  if (-not $hit) {                                                # its title has changed since; the program's name at the end has not
    $tail = Fold (($wanted -split ' - ')[-1]); $hit = @($all | Where-Object { $tail.Length -ge 4 -and (Fold $_.name).EndsWith($tail) })
    if (-not $hit) { $words = $f.Split(' ') | Where-Object { $_.Length -ge 4 }; $hit = @($all | Where-Object { $n = Fold $_.name; $words -and -not @($words | Where-Object { -not $n.Contains($_) }) }) }
  }
  if (-not $hit) { Fail ('Böyle bir pencere yok. Açık olanlar: ' + (($all | ForEach-Object { Short $_.name 50 }) -join '; ') + '. Ayrıca: görev çubuğu, masaüstü.') }
  if ($hit.Count -gt 1) { Fail 'Birden fazla pencere eşleştiği için durdum.' }
  $hit[0]
}
function Use($w) { if ($w) { $script:used = @{ handle = $w.handle; time = [DateTime]::UtcNow } }; $w }
$used = @{ handle = [IntPtr]::Zero; time = [DateTime]::MinValue }
function Text-Of($e, $limit) {
  $p = $null
  if ($e.TryGetCurrentPattern($VP, [ref]$p)) { try { if ($p.Current.Value) { return $p.Current.Value } } catch { } }
  if ($e.TryGetCurrentPattern($TP, [ref]$p)) { try { return $p.DocumentRange.GetText($limit) } catch { } }
  if ($e.TryGetCurrentPattern([Windows.Automation.SelectionPattern]::Pattern, [ref]$p)) { try { return (@($p.Current.GetSelection()) | ForEach-Object { $_.Current.Name }) -join ', ' } catch { } }
  ''
}
function Rows($window) {
  $request = [Windows.Automation.CacheRequest]::new()
  foreach ($p in $AE::NameProperty, $AE::ControlTypeProperty, $AE::IsOffscreenProperty, $AE::IsPasswordProperty, $AE::HelpTextProperty, $AE::ClassNameProperty, $AE::BoundingRectangleProperty, $AE::NativeWindowHandleProperty,
    [Windows.Automation.TogglePattern]::ToggleStateProperty, [Windows.Automation.SelectionItemPattern]::IsSelectedProperty) { $request.Add($p) }
  $scope = $request.Activate()
  try { $found = $window.el.FindAll('Descendants', $Yes) } finally { $scope.Dispose() }
  $label = ''; $rows = [Collections.Generic.List[object]]::new(); $clock = [Diagnostics.Stopwatch]::StartNew()
  foreach ($e in $found) {
    if ($rows.Count -ge 700 -or $clock.Elapsed.TotalSeconds -gt 8) { break }
    try {
      $c = $e.Cached; if ($c.IsPassword -or $c.ClassName -eq 'UIProperty') { continue }      # the columns of a file list
      if ($c.IsOffscreen -and ($c.BoundingRectangle.IsEmpty -or $c.BoundingRectangle.Width -lt 1)) { continue }      # hidden; what is only scrolled away stays
      $type = $c.ControlType.ProgrammaticName.Replace('ControlType.', ''); $name = Short $(if ($c.Name) { $c.Name } else { $c.HelpText }) 300
      if ($type -eq 'Pane' -and $c.ClassName -in 'Button', 'Edit', 'ComboBox' -and $c.NativeWindowHandle) {
        $h = [IntPtr]$c.NativeWindowHandle; $type = $c.ClassName; if ($type -eq 'Edit' -and [CA]::Secret($h)) { continue }
        $t = if ($type -eq 'Button') { '' } else { [CA]::Text($h) }; if ($type -ne 'Button') { $name = $label }
        if ($name) { $rows.Add([pscustomobject]@{ el = $e; type = $type; name = $name.Replace('&', ''); text = $t; away = $false; hwnd = $h }) }; continue
      }
      if ($name -and ($type -eq 'Text' -or $c.ClassName -eq 'Static')) { $label = $name }
      $text = if ($type -in $WRITE) { Short (Text-Of $e 3000) 3000 } else { '' }
      if ($type -in 'Edit', 'Document' -and -not $name) { $name = 'yazı alanı' }
      if ($name -or $text) { $rows.Add([pscustomobject]@{ el = $e; type = $type; name = $name; text = $text; away = $c.IsOffscreen; hwnd = $null }) }
    } catch { }
  }
  , $rows
}
function State($r) {
  try {
    if ($r.type -in 'CheckBox', 'Button' -and $r.el.GetCachedPropertyValue([Windows.Automation.TogglePattern]::ToggleStateProperty, $true) -eq 'On') { return ' (seçili)' }
    if ($r.type -in 'RadioButton', 'TabItem', 'ListItem', 'TreeItem' -and $r.el.GetCachedPropertyValue([Windows.Automation.SelectionItemPattern]::IsSelectedProperty, $true) -eq $true) { return ' (seçili)' }
  } catch { }
  ''
}
function Show($rows) {
  $named = @{}; foreach ($r in $rows) { if ($r.type -in $PRESS) { $named[$r.name] = 1 } }
  $seen = @{}; $i = 0; $listed = 0; $lines = foreach ($r in @($rows | Where-Object hwnd) + @($rows | Where-Object { -not $_.hwnd })) {      # a file dialog's own fields before its long list
    $i++; if ($r.type -in 'ListItem', 'DataItem' -and ++$listed -gt 40) { if ($listed -eq 41) { '(listede daha çok öğe var; adıyla basabilirsin)' }; continue }
    $key = "$($r.type)|$($r.name)|$($r.text)"
    if (($seen[$key] -and $r.type -ne 'TabItem') -or ($r.type -in 'Text', 'Image' -and $named[$r.name]) -or ($r.type -in 'Pane', 'Group', 'TitleBar', 'ScrollBar', 'Thumb', 'Separator', 'Window', 'Custom' -and -not $r.text)) { continue }
    $seen[$key] = 1
    "$i. $($r.type) · $(Short $r.name 80)$(State $r)" + $(if ($r.text -and $r.text -ne $r.name) { " · $(Short $r.text 400)" }) + $(if ($r.away) { ' (kaydırınca görünür)' })
  }
  $all = $lines -join "`n"
  if (-not $all) { return '(adı olan öğe yok; ekran ile bak)' }
  if ($all.Length -gt 6000) { $all.Substring(0, 6000) } else { $all }
}
function Find($rows, $order, $name, $kinds) {
  if ($order.sira) { if ($order.sira -lt 1 -or $order.sira -gt $rows.Count) { Fail 'Bu sırada öğe yok. Yeniden oku.' }; return $rows[$order.sira - 1] }
  $name = ([string]$name) -replace '^\s*(?:\d+\.\s+)?(?:(?:Button|SplitButton|CheckBox|RadioButton|MenuItem|TabItem|Hyperlink|ListItem|ComboBox|DataItem|TreeItem|Edit|Document)\s+·\s+)?', ''      # as the list shows it
  $pool = @($rows | Where-Object { $_.type -in $kinds }); $f = Fold $name
  if (-not $f) {
    if ([object]::ReferenceEquals($kinds, $WRITE)) { $edit = @($pool | Where-Object type -in 'Edit', 'Document'); if ($edit.Count -eq 1) { return $edit[0] } }
    Fail ('Öğe adını ver. Alanlar: ' + (($pool | ForEach-Object { Short $_.name 40 } | Select-Object -Unique) -join ', '))
  }
  $exact = @($pool | Where-Object { (Fold $_.name) -eq $f })
  if ($exact) {                                                   # a page's own button before a menu link with the same name
    $button = @($exact | Where-Object type -eq 'Button'); if ($button) { return $button[-1] }
    return $exact[0]
  }
  $near = @($pool | Where-Object { (Fold $_.name).Contains($f) })
  if ($near.Count -eq 1 -and -not $order.enter -and [object]::ReferenceEquals($kinds, $WRITE)) { return $near[0] }
  if ($near) { Fail ('Tam adını ver: ' + (($near | Select-Object -First 8 | ForEach-Object { Short $_.name 120 }) -join ' | ')) }
  if ([object]::ReferenceEquals($kinds, $PRESS)) {
    $field = @($rows | Where-Object { $_.type -in 'Edit', 'Document' -and $f -and (Fold $_.name).Contains($f) })[0]
    if ($field) { Fail "'$($field.name)' bir yazı alanı, basılmaz. Yazmak için: eylem yaz, alan '$(Short $field.name 60)', yazi metin, gerekiyorsa enter true." }
  }
  if ($name -match '^\d{1,3}$' -and [int]$name -ge 1 -and [int]$name -le $rows.Count) { Fail "'$name' adlı öğe yok. Sıra numarası değil ad ver; $name. satırdaki: '$($rows[[int]$name - 1].name)'." }
  $some = (($pool | ForEach-Object { Short $_.name 30 } | Select-Object -Unique) -join ', ')
  Fail ("'$name' yok. Olanlar: " + (Short $some 500))
}
function Press($r, $window) {
  if ($r.hwnd) { [CA]::Push($r.hwnd); return }
  $e = $r.el; if (-not $e.Current.IsEnabled) { Fail "'$($r.name)' şu an basılamıyor (etkin değil)." }
  $p = $null
  if ($r.away -and $e.TryGetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern, [ref]$p)) { try { $p.ScrollIntoView(); Start-Sleep -Milliseconds 200 } catch { } }
  $p = $null
  if ($e.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$p)) { $p.Invoke(); return }
  if ($e.TryGetCurrentPattern([Windows.Automation.TogglePattern]::Pattern, [ref]$p)) { $p.Toggle(); return }
  if ($e.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $p.Select(); return }
  if ($e.TryGetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$p)) { if ($p.Current.ExpandCollapseState -eq 'Collapsed') { $p.Expand() } else { $p.Collapse() }; return }
  if (-not [CA]::Front($window.handle)) { Fail 'Pencere öne gelmedi.' }
  $b = $e.Current.BoundingRectangle; [CA]::Click([int]($b.X + $b.Width / 2), [int]($b.Y + $b.Height / 2))
}
function Arrived($before) { $old = @($before | ForEach-Object { $_.handle }); @(Windows-Now | Where-Object { $_.handle -notin $old })[0] }
function After($window, $rows, $before) {
  Start-Sleep -Milliseconds 400
  $now = Arrived $before
  if (-not $now) { $now = @(Windows-Now | Where-Object { $_.handle -eq $window.handle })[0] }
  [void](Use $now)
  if (-not $now) { return "Tamam. O pencere kapandı.`n" + (Listing) }
  # A second "Untitled" tab and a box that is ticked now are changes too: count what is alike, and look at the state.
  $old = @{}; foreach ($r in $rows) { $old["$($r.type)|$($r.name)|$($r.text)|$(State $r)"] += 1 }
  $fresh = Rows $now; $changed = @($fresh | Where-Object { $k = "$($_.type)|$($_.name)|$($_.text)|$(State $_)"; $old[$k] -= 1; $old[$k] -lt 0 })
  "Tamam. Pencere: $($now.name)`nDeğişen:`n" + $(if ($changed) { Show $changed } elseif ($fresh.Count -lt $rows.Count - 2) { "(yeni öğe yok; $($rows.Count - $fresh.Count) öğe kapandı)" } else { '(öğelerde değişiklik yok; ekran ile bak, aynı düğmeyi tekrarlama)' })
}
function Open-It($what) {
  $before = @(Windows-Now); $titles = @{}; foreach ($b in $before) { $titles[$b.handle] = $b.name }; $label = $what; $link = $what -match '[./]' -and $what -notmatch '^[A-Za-z]:|\.exe$' -or $what -match '^ms-settings:'
  if ($what -match '^(?:[\w-]+\.)+[a-z]{2,24}(?::\d+)?(?:[/?#]\S*)?$' -and $what -notmatch '\.(?:exe|lnk|txt|pdf|docx?|xlsx?|bat|ps1|msi|zip)$') { $what = 'https://' + $what }      # "example.com" as people say it
  if ($what -match '^(?:https?://|ms-settings:)') { Start-Process $what }
  elseif ($what -match '^([A-Za-z]:|~|%|\\\\)') {
    $path = [Environment]::ExpandEnvironmentVariables($what); if ($path[0] -eq '~') { $path = $env:USERPROFILE + $path.Substring(1) }
    if (-not (Test-Path -LiteralPath $path)) { Fail "Windows'ta böyle bir dosya yok: $path" }
    Start-Process -FilePath $path
  } else {
    $f = Fold $what; $f = ($f -replace '\W+', ' ').Trim(); if ($SPOKEN[$f]) { $f = $SPOKEN[$f] }
    $apps = Get-StartApps | ForEach-Object { $n = (Fold $_.Name) -replace '\W+', ' '; $score = if ($n -eq $f) { 3 } elseif ($n.StartsWith($f)) { 2 } elseif ($n.Contains($f)) { 1 } else { 0 }; if ($score) { [pscustomobject]@{ s = $score; name = $_.Name; id = $_.AppID } } }
    $best = $apps | Sort-Object @{ e = { -$_.s } }, @{ e = { $_.name.Length } } | Select-Object -First 1
    if (-not $best) { Fail "Windows'ta böyle bir uygulama yok. İngilizce adını dene (calculator, notepad, file explorer, settings)." }
    $label = $best.name; Start-Process explorer.exe "shell:AppsFolder\$($best.id)"
  }
  for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 300
    $new = Arrived $before
    if ($new) { Start-Sleep -Milliseconds 700; $new = @(Windows-Now | Where-Object { $_.handle -eq $new.handle })[0]; if ($new) { [void][CA]::Front($new.handle); [void](Use $new); if ($link) { Start-Sleep -Milliseconds 1200 }; return "Açıldı: $label`n" + (Read-It $new '') } }
    if ($link -and $i -ge 3) {                                     # a new tab, or the program that was open already: its title changes
      $other = @(Windows-Now | Where-Object { $_.front -and $titles.ContainsKey($_.handle) -and ($titles[$_.handle] -ne $_.name -or $i -ge 14) })[0]
      if ($other -and $other.name -notmatch '^(Untitled|New tab|Yeni sekme|https?:|about:)') { Start-Sleep -Milliseconds 1200; [void](Use $other); return "Açıldı: $label`n" + (Read-It $other '') }
    }
    if ($i -eq 12) { $same = @(Windows-Now)[0]; if ($same -and $same.front -and (Fold $same.name).Contains((Fold $label))) { [void](Use $same); return "$label zaten açıktı, öne geldi.`nPencere: $($same.name)`n" + (Show (Rows $same)) } }
  }
  "$label başlatıldı ama yeni pencere görülmedi (zaten açık olabilir).`n" + (Listing)
}
function Check-Focus($handle, $e) {
  try {
    $focused = $AE::FocusedElement
    if ($e -and $focused -and [Windows.Automation.Automation]::Compare($e, $focused) -and [CA]::IsFront($handle)) { return }
  } catch { }
  Fail 'Yazı alanının odakta olduğunu doğrulayamadığım için durdum.'
}
function Type-Text($handle, $e, [string]$text) {
  $text = $text.Replace("`r`n", "`n").Replace("`r", "`n")
  $pos = 0
  while ($pos -lt $text.Length) {
    $end = [Math]::Min($pos + 128, $text.Length)
    if ($end -lt $text.Length -and [char]::IsHighSurrogate($text[$end - 1])) { $end-- }
    Check-Focus $handle $e
    [CA]::Type($text.Substring($pos, $end - $pos))
    $pos = $end
  }
}
function Write-It($order) {
  $before = @(Windows-Now); $w = Use (Target $order.pencere); $rows = Rows $w; $r = Find $rows $order $order.oge $WRITE; $e = $r.el
  if ($e.Current.IsPassword) { Fail 'Parola alanına yazmıyorum; onu kullanıcı girer.' }
  if (-not [CA]::Front($w.handle)) { Fail 'Pencere öne gelmedi, yazmadım.' }
  try { $e.SetFocus() } catch { Fail 'Yazı alanına odaklanamadığım için durdum.' }
  Start-Sleep -Milliseconds 150
  Check-Focus $w.handle $e
  if ($r.hwnd) {
    [CA]::Text($r.hwnd, [string]$order.yazi); if ([CA]::Text($r.hwnd) -ne [string]$order.yazi) { Fail 'Yazı alana girmedi.' }
    if ($order.enter) { Check-Focus $w.handle $e; [CA]::Press(13, $false); Start-Sleep -Milliseconds 600 }
    return After $w $rows $before
  }
  $new = ([string]$order.yazi); $old = [string](Text-Of $e 200000); $p = $null; $done = $false; $note = ''
  if ($r.type -eq 'Document' -and $old.Trim()) {                  # never replace a text that is already there
    Check-Focus $w.handle $e; [CA]::Press(35, $true)
    if ($old -notmatch '[\r\n]$') { $new = "`n" + $new }
    Type-Text $w.handle $e $new; $done = $true; $note = ' Alanda yazı vardı; silmedim, sonuna ekledim.'
  } elseif ($e.TryGetCurrentPattern($VP, [ref]$p) -and -not $p.Current.IsReadOnly) { try { $p.SetValue($new); $done = $true } catch { } }
  if (-not $done) {
    if ($old) { Check-Focus $w.handle $e; [CA]::Press(65, $true) }
    Type-Text $w.handle $e $new
  }
  $lines = { param($t) ([string]$t).Replace("`r`n", "`n").Replace("`r", "`n") }
  for ($i = 0; $i -lt 10; $i++) { Start-Sleep -Milliseconds 150; if ((& $lines (Text-Of $e 200000)).Contains((& $lines $new))) { break } }
  if ($i -eq 10) { Fail 'Yazı alana girmedi ya da doğrulanamadı. ekran ile bak.' }
  if ($order.enter) { Check-Focus $w.handle $e; [CA]::Press(13, $false); Start-Sleep -Milliseconds 600 }
  (After $w $rows $before) + $note
}
function Close-It($order) {
  $before = @(Windows-Now); $w = Target $order.pencere; $rows = Rows $w; $p = $null
  if ($w.name -in 'görev çubuğu', 'masaüstü') { Fail 'Bu kapatılmaz.' }
  if (-not $w.el.TryGetCurrentPattern([Windows.Automation.WindowPattern]::Pattern, [ref]$p)) { Fail 'Bu pencere kapatılamıyor.' }
  $p.Close()
  for ($i = 0; $i -lt 20; $i++) { Start-Sleep -Milliseconds 200; if (-not @(Windows-Now | Where-Object { $_.handle -eq $w.handle })) { $more = @(Windows-Now | Where-Object { $_.pid -eq $w.pid }); return "Kapandı: $($w.name)" + $(if ($more) { "`nBu programın açık kalan pencereleri: " + (($more | ForEach-Object { Short $_.name 60 }) -join '; ') }) }; if (Arrived $before) { break } }
  if ($order.zorla) { Stop-Process -Id $w.pid -Force; Start-Sleep -Milliseconds 500; return "Sonlandırıldı: $($w.name)" }
  Fail ("Pencere kapanmadı; bir şey soruyor olabilir. Ne yapılacağını kullanıcı söylemediyse sor.`n" + (After $w $rows $before))
}
function Run-It($order) {
  $seconds = [Math]::Max(1, [Math]::Min(300, [int]$order.sure)); $code = "`$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; Set-Location ~; " + $order.komut
  $info = [Diagnostics.ProcessStartInfo]::new('powershell.exe', '-NoProfile -NonInteractive -OutputFormat Text -EncodedCommand ' + [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code)))
  $info.UseShellExecute = $false; $info.CreateNoWindow = $true; $info.RedirectStandardOutput = $true; $info.RedirectStandardError = $true
  $info.StandardOutputEncoding = [Text.Encoding]::UTF8; $info.StandardErrorEncoding = [Text.Encoding]::UTF8
  $run = [Diagnostics.Process]::Start($info); $out = $run.StandardOutput.ReadToEndAsync(); $err = $run.StandardError.ReadToEndAsync()
  $late = -not $run.WaitForExit($seconds * 1000)
  if ($late) { taskkill /T /F /PID $run.Id 2>$null | Out-Null }
  [void]$out.Wait(3000); $text = $(if ($out.IsCompleted) { $out.Result }) ; if ($err.Wait(1000)) { $text += $err.Result }
  if ($text -match '#< CLIXML') {                                 # errors come wrapped in XML
    $text = ($text -replace '(?s)#< CLIXML.*', '') + (([regex]::Matches($text, '<S S="Error">(.*?)</S>') | ForEach-Object { $_.Groups[1].Value }) -join '')
    $text = [Net.WebUtility]::HtmlDecode(($text -replace '_x000D__x000A_', "`n"))
  }
  $text = $text.Trim(); if (-not $text) { $text = '(çıktı yok)' }; if ($text.Length -gt 58000) { $text = $text.Substring(0, 58000) + "`n(çıktı kısaltıldı)" }
  if ($late) { $text + "`nHATA: $seconds saniyede bitmedi." } elseif ($run.ExitCode) { $text + "`nHATA: çıkış kodu $($run.ExitCode)" } else { $text }
}
$VK = @{ enter=13; return=13; esc=27; escape=27; tab=9; space=32; backspace=8; delete=46; del=46; insert=45; home=36; end=35; left=37; up=38; right=39; down=40; pageup=33; page_up=33; pagedown=34; page_down=34
  ctrl=17; control=17; shift=16; alt=18; super=91; win=91; logo=91; plus=187; equal=187; minus=189; comma=188; period=190; print=44; menu=93 }
function Keys($order) {
  $handle = [CA]::GetForegroundWindow()
  if ($handle -eq [IntPtr]::Zero) { Fail "Windows'ta önde pencere yok." }
  if ($order.tuslar) {
    $parts = @(([string]$order.tuslar).ToLowerInvariant().Split('+') | ForEach-Object { $_.Trim() }); $codes = foreach ($k in $parts) {
      if ($VK[$k]) { $VK[$k] } elseif ($k -match '^[a-z0-9]$') { [int][char]$k.ToUpperInvariant() } elseif ($k -match '^f(\d{1,2})$') { 111 + [int]$Matches[1] } else { Fail "Bu tuş tanınmıyor: $k" } }
    $codes = @($codes); $mods = [uint16[]]@($codes | Select-Object -SkipLast 1)
    [CA]::Chord($mods, [uint16]$codes[-1])
  } else {
    $e = $null; try { $e = $AE::FocusedElement } catch { }
    if ($e -and $e.Current.IsPassword) { Fail 'Parola alanına yazmıyorum; onu kullanıcı girer.' }
    Type-Text $handle $e $order.metin
  }
  if ($order.enter) { Start-Sleep -Milliseconds 100; if (-not $order.tuslar) { Check-Focus $handle $e }; [CA]::Press(13, $false) }
  Start-Sleep -Milliseconds 300
  $w = @(Windows-Now)[0]; "Girdi Windows'a gönderildi. Öndeki pencere: " + $(if ($w -and $w.front) { $w.name } else { 'yok (masaüstü ya da Başlat menüsü)' })
}
function Lines($text, $ara) {
  $all = $text -split "`n"; $f = Fold $ara; $found = @(); $upto = -1
  for ($i = 0; $i -lt $all.Count -and $found.Count -lt 30; $i++) {
    if ((Fold $all[$i]).Contains($f)) { for ($k = [Math]::Max($upto + 1, $i - 1); $k -le [Math]::Min($all.Count - 1, $i + 2); $k++) { $found += Short $all[$k] 500; $upto = $k } }
  }
  $found -join "`n"
}
function Said($rows) { ($rows | ForEach-Object { "$($_.type) · $($_.name) $($_.text)" }) -join "`n" }
function Read-It($w, $ara) {
  $rows = Rows $w; $page = @($rows | Where-Object { $_.type -eq 'Document' -and $_.text -match '^(https?|file|edge|chrome)' })[0]; $p = $null; $text = ''
  if ($page -and $page.el.TryGetCurrentPattern($TP, [ref]$p)) { $text = $p.DocumentRange.GetText(300000) -replace '\ufffc', '' -replace '[ \t\u00a0]+', ' ' -replace '(\s*\n\s*)+', "`n" }
  if ($ara) {
    $found = Lines $(if ($text) { $text } else { Said $rows }) $ara
    if (-not $found -and -not $text) {                              # long lists make their lower rows only when they are scrolled to
      $can = [Windows.Automation.PropertyCondition]::new($AE::IsScrollPatternAvailableProperty, $true)
      foreach ($box in $w.el.FindAll('Descendants', $can)) {
        if ($found -or -not $box.TryGetCurrentPattern([Windows.Automation.ScrollPattern]::Pattern, [ref]$p) -or -not $p.Current.VerticallyScrollable) { continue }
        foreach ($at in 20, 40, 60, 80, 100) { try { $p.SetScrollPercent(-1, $at) } catch { break }; Start-Sleep -Milliseconds 350; $found = Lines (Said (Rows $w)) $ara; if ($found) { break } }
      }
    }
    if (-not $found) { Fail "'$ara' burada geçmiyor." }
    return "Pencere: $($w.name)`n" + $found
  }
  if ($text) {                                                      # menus come first; the text begins with the first long line
    $lines = $text -split "`n"; $n = 0; while ($n -lt $lines.Count -and $n -lt 400 -and $lines[$n].Length -lt 90) { $n++ }
    if ($n -ge $lines.Count -or $n -ge 400) { $n = 0 }; $text = ($lines | Select-Object -Skip ([Math]::Max(0, $n - 3))) -join "`n"
    $text = "SAYFANIN YAZISI (devamı için oku, ara):`n" + $text.Substring(0, [Math]::Min(3500, $text.Length)) + "`nÖĞELER:`n"
  }
  "Pencere: $($w.name)`n" + $text + (Show $rows)
}
function Do-It($order) {
  switch ($order.eylem) {
    'durum' { return Listing }
    'komut' { return Run-It $order }
  }
  if (Get-Process LogonUI -ErrorAction SilentlyContinue) { Fail "Windows kilitli ya da bir izin penceresi açık. Onu kullanıcı açar." }
  switch ($order.eylem) {
    'ac' { return Open-It ([string]$order.ne).Trim() }
    'kapat' { return Close-It $order }
    'klavye' { return Keys $order }
    'fare' { [CA]::Mouse($order.tur, $order.x, $order.y, $order.x2, $order.y2, [int]$order.miktar, [string]$order.dugme); return 'Tamam.' }
    'yaz' { return Write-It $order }
    'oku' { return Read-It (Use (Target $order.pencere)) $order.ara }
    'bas' {
      $before = @(Windows-Now); $w = Use (Target $order.pencere); $rows = Rows $w; $first = $rows; $names = @($order.oge); $n = 0
      if (-not $names) { $names = @('') }
      foreach ($name in $names) {
        for ($try = 0; ; $try++) {
          try { $r = Find $rows $order $name $PRESS; break } catch {
            if ($n -eq 0 -or $try -ge 8) { throw }                # the press before opened something else, a little later
            Start-Sleep -Milliseconds 250; $new = Arrived $before; if ($new) { $w = $new }; $rows = Rows $w
          }
        }
        Press $r $w; $n++; Start-Sleep -Milliseconds 120
      }
      return After $w $first $before
    }
  }
  Fail 'Bu eylem yok.'
}

$utf = [Text.UTF8Encoding]::new($false, $false)              # the default one throws on half an emoji, such as in a cut window title
$last = [DateTime]::UtcNow; New-Item "$here\hazir" -ItemType File -Force | Out-Null
while (([DateTime]::UtcNow - $last).TotalMinutes -lt 10) {
  foreach ($file in [IO.Directory]::GetFiles($here, 'istek-*.json')) {
    try { $order = [IO.File]::ReadAllText($file) | ConvertFrom-Json; if (-not $order.son) { continue }; [IO.File]::Move($file, "$file.alindi"); [IO.File]::Delete("$file.alindi") } catch { continue }      # still being written
    try { $answer = [string](Do-It $order) } catch { $m = $_.Exception.Message; $answer = if ($m.StartsWith('HATA: ')) { $m } else { 'HATA: Windows içinde: ' + (Short $m 300) } }
    $id = [IO.Path]::GetFileNameWithoutExtension($file).Substring(6)
    [IO.File]::WriteAllText("$here\cevap-$id.tmp", $answer, $utf); [IO.File]::Move("$here\cevap-$id.tmp", "$here\cevap-$id.txt"); $last = [DateTime]::UtcNow
  }
  Start-Sleep -Milliseconds 60
}
[IO.File]::Delete("$here\hazir")
