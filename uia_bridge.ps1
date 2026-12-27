$ErrorActionPreference = 'Stop'
[Console]::InputEncoding  = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding           = New-Object System.Text.UTF8Encoding($false)

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes

Add-Type @"
using System;
using System.Runtime.InteropServices;

public static class WinBridge {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }

    [StructLayout(LayoutKind.Sequential)]
    public struct POINT { public int X, Y; }

    public const int SW_RESTORE = 9;
    public const int SW_SHOW = 5;
    public const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
    public const uint MOUSEEVENTF_LEFTUP   = 0x0004;
    public const byte VK_MENU = 0x12;
    public const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    public const uint KEYEVENTF_KEYUP = 0x0002;

    [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT lpPoint);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, int dx, int dy, uint dwData, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);

    public static bool ForceForeground(IntPtr hWnd) {
        if (hWnd == IntPtr.Zero) return false;
        if (IsIconic(hWnd)) {
            ShowWindow(hWnd, SW_RESTORE);
        } else {
            ShowWindow(hWnd, SW_SHOW);
        }
        IntPtr fg = GetForegroundWindow();
        if (fg == hWnd) return true;

        uint dummy;
        uint curTid = GetCurrentThreadId();
        uint fgTid = fg != IntPtr.Zero ? GetWindowThreadProcessId(fg, out dummy) : 0;
        uint targetTid = GetWindowThreadProcessId(hWnd, out dummy);

        bool attachedFg = false;
        bool attachedTarget = false;
        try {
            if (fgTid != 0 && fgTid != curTid) attachedFg = AttachThreadInput(curTid, fgTid, true);
            if (targetTid != 0 && targetTid != curTid) attachedTarget = AttachThreadInput(curTid, targetTid, true);
            BringWindowToTop(hWnd);
            if (!SetForegroundWindow(hWnd)) {
                // Tap Alt once to bypass foreground lock cleanly
                keybd_event(VK_MENU, 0, KEYEVENTF_EXTENDEDKEY, UIntPtr.Zero);
                keybd_event(VK_MENU, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, UIntPtr.Zero);
                BringWindowToTop(hWnd);
                SetForegroundWindow(hWnd);
            }
        } finally {
            if (attachedTarget) AttachThreadInput(curTid, targetTid, false);
            if (attachedFg) AttachThreadInput(curTid, fgTid, false);
        }
        return GetForegroundWindow() == hWnd;
    }

    public static void ClickAndRestore(int x, int y) {
        POINT oldPt;
        bool hadOld = GetCursorPos(out oldPt);
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(18);
        mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(18);
        mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, UIntPtr.Zero);
        if (hadOld) {
            System.Threading.Thread.Sleep(20);
            SetCursorPos(oldPt.X, oldPt.Y);
        }
    }
}
"@

# Enable Per-Monitor V2 DPI awareness so UIA BoundingRectangle matches Win32 pixel coordinates 1:1
try { [void][WinBridge]::SetProcessDpiAwarenessContext([IntPtr](-4)) } catch {}

function Write-JsonLine($obj) {
    $json = $obj | ConvertTo-Json -Compress -Depth 4
    [Console]::Out.WriteLine($json)
    [Console]::Out.Flush()
}

function Find-TargetProcess($target) {
    $procNames = if ($target -eq 'antigravity') { @('Antigravity') } else { @('DeepSeek Harness') }
    $best = $null
    $bestArea = -1
    foreach ($pn in $procNames) {
        $procs = Get-Process -Name $pn -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 }
        foreach ($p in $procs) {
            $wr = New-Object WinBridge+RECT
            $area = 0
            if ([WinBridge]::GetWindowRect($p.MainWindowHandle, [ref]$wr)) {
                $w = [Math]::Max(0, $wr.Right - $wr.Left)
                $h = [Math]::Max(0, $wr.Bottom - $wr.Top)
                $area = $w * $h
            }
            if ($null -eq $best -or $area -gt $bestArea) {
                $best = $p
                $bestArea = $area
            }
        }
    }
    return $best
}

function Get-SafeClickPoint($rect, $winRect) {
    if ($null -eq $rect -or [double]::IsInfinity($rect.X) -or [double]::IsNaN($rect.X)) { return $null }
    if ($rect.Width -lt 8 -or $rect.Height -lt 8) { return $null }
    $cx = [int]($rect.X + [Math]::Min(120.0, [Math]::Max(20.0, $rect.Width * 0.25)))
    $cy = [int]($rect.Y + [Math]::Min(24.0, [Math]::Max(8.0, $rect.Height * 0.5)))
    # Ensure inside visible window bounds
    if ($cx -lt ($winRect.Left + 4) -or $cx -gt ($winRect.Right - 4)) { return $null }
    if ($cy -lt ($winRect.Top + 4) -or $cy -gt ($winRect.Bottom - 4)) { return $null }
    return @{ x = $cx; y = $cy }
}

function Try-InvokeOrClick($el, $winRect) {
    if ($null -eq $el) { return $false }
    try {
        $pat = $null
        if ($el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) {
            $pat.Invoke()
            return $true
        }
    } catch {}
    try {
        $pt = Get-SafeClickPoint $el.Current.BoundingRectangle $winRect
        if ($null -ne $pt) {
            [WinBridge]::ClickAndRestore($pt.x, $pt.y)
            return $true
        }
    } catch {}
    return $false
}

function Find-AntigravityInput($root, $winRect) {
    # 1. Exact match: Name == "Message input"
    $cond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, "Message input"
    )
    $el = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond)
    if ($null -ne $el) {
        $pt = Get-SafeClickPoint $el.Current.BoundingRectangle $winRect
        if ($null -ne $pt) { return @{ el = $el; pt = $pt; method = 'uia_exact_message_input' } }
    }

    # 2. Fallback: focusable ComboBox or Edit in lower half of window with width >= 250
    $orCond = New-Object System.Windows.Automation.OrCondition(
        (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Edit)),
        (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::ComboBox))
    )
    $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $orCond)
    $winMidY = ($winRect.Top + $winRect.Bottom) / 2.0
    $best = $null
    $bestY = -1
    for ($i = 0; $i -lt $all.Count; $i++) {
        $c = $all.Item($i)
        try {
            if (-not $c.Current.IsKeyboardFocusable) { continue }
            $r = $c.Current.BoundingRectangle
            if ($r.Width -lt 250 -or $r.Height -lt 20) { continue }
            if ($r.Y -lt $winMidY) { continue }
            $pt = Get-SafeClickPoint $r $winRect
            if ($null -ne $pt -and $r.Y -gt $bestY) {
                $bestY = $r.Y
                $best = @{ el = $c; pt = $pt; method = 'uia_fallback_lower_input' }
            }
        } catch {}
    }
    return $best
}

function Find-DshInput($root, $winRect) {
    $editCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Edit
    )
    $edits = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $editCond)

    $exact = $null
    $byName = $null
    $fallback = $null
    $fallbackY = -1
    $winW = $winRect.Right - $winRect.Left
    $winMidY = ($winRect.Top + $winRect.Bottom) / 2.0

    for ($i = 0; $i -lt $edits.Count; $i++) {
        $c = $edits.Item($i)
        try {
            $cls = [string]$c.Current.ClassName
            $name = [string]$c.Current.Name
            $r = $c.Current.BoundingRectangle
            if ([double]::IsInfinity($r.X) -or $r.Width -lt 180 -or $r.Height -lt 20) { continue }
            if ($cls -match 'searchInput|keyboard-proxy') { continue }
            if ($name -match '搜索会话|每天额度|笔记条数|原文轮数|久未开口|每轮开头提示') { continue }
            $pt = Get-SafeClickPoint $r $winRect
            if ($null -eq $pt) { continue }

            # 1. Exact DSH InputBar class
            if ($cls -match 'GRgSLq_input' -or ($cls -match '_input($|\s)' -and $r.Width -ge 250)) {
                $exact = @{ el = $c; pt = $pt; method = 'uia_exact_dsh_input' }
                break
            }
            # 2. Known composer placeholder / aria-label
            if ($name -match '发消息|创建任务|输入消息|问点什么|Message|Send') {
                $byName = @{ el = $c; pt = $pt; method = 'uia_name_dsh_input' }
            }
            # 3. Fallback: wide focusable Edit in right main pane & lower half
            if ($c.Current.IsKeyboardFocusable -and $r.Width -ge 300 -and $r.X -ge ($winRect.Left + [Math]::Min(300, $winW * 0.2)) -and $r.Y -ge $winMidY) {
                if ($r.Y -gt $fallbackY) {
                    $fallbackY = $r.Y
                    $fallback = @{ el = $c; pt = $pt; method = 'uia_fallback_dsh_input' }
                }
            }
        } catch {}
    }
    if ($null -ne $exact) { return $exact }
    if ($null -ne $byName) { return $byName }
    return $fallback
}

function Ensure-DshChatPage($root, $winRect) {
    # If DSH is currently on a plugin panel (e.g. World console), switch back to selected session or click 新建会话
    $treeCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::TreeItem
    )
    $items = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $treeCond)
    $selectedRow = $null
    $firstRow = $null
    for ($i = 0; $i -lt $items.Count; $i++) {
        $it = $items.Item($i)
        try {
            $cls = [string]$it.Current.ClassName
            if ($cls -match 'sessionRow') {
                $pt = Get-SafeClickPoint $it.Current.BoundingRectangle $winRect
                if ($null -ne $pt) {
                    if ($null -eq $firstRow) { $firstRow = $it }
                    if ($cls -match 'selected') {
                        $selectedRow = $it
                        break
                    }
                }
            }
        } catch {}
    }
    $targetRow = if ($null -ne $selectedRow) { $selectedRow } else { $firstRow }
    if ($null -ne $targetRow) {
        if (Try-InvokeOrClick $targetRow $winRect) { return 'clicked_session_row' }
    }

    # Otherwise click 新建会话 button in sidebar
    $btnCond = New-Object System.Windows.Automation.AndCondition(
        (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)),
        (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, "新建会话"))
    )
    $btns = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)
    $bestBtn = $null
    for ($i = 0; $i -lt $btns.Count; $i++) {
        $b = $btns.Item($i)
        $cls = [string]$b.Current.ClassName
        if ($cls -match 'newSession') { $bestBtn = $b; break }
        if ($null -eq $bestBtn) { $bestBtn = $b }
    }
    if ($null -ne $bestBtn) {
        if (Try-InvokeOrClick $bestBtn $winRect) { return 'clicked_new_session' }
    }
    return ''
}

function Handle-Focus($req) {
    $target = [string]$req.target
    $clickInput = if ($null -ne $req.click_input) { [bool]$req.click_input } else { $true }
    $dryRun = if ($null -ne $req.dry_run) { [bool]$req.dry_run } else { $false }

    $proc = Find-TargetProcess $target
    if ($null -eq $proc) {
        return @{ ok = $false; reason = 'not_running'; target = $target; detail = "Target process not running" }
    }

    $hwnd = $proc.MainWindowHandle
    if (-not $dryRun) {
        $wasMin = [WinBridge]::IsIconic($hwnd)
        [void][WinBridge]::ForceForeground($hwnd)
        Start-Sleep -Milliseconds $(if ($wasMin) { 220 } else { 85 })
    }

    $winRect = New-Object WinBridge+RECT
    [void][WinBridge]::GetWindowRect($hwnd, [ref]$winRect)

    $root = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    $found = $null

    if ($target -eq 'antigravity') {
        $found = Find-AntigravityInput $root $winRect
        if ($null -eq $found -and -not $dryRun) {
            # Try once more after short delay (in case Chromium just woke UIA tree)
            Start-Sleep -Milliseconds 180
            $found = Find-AntigravityInput $root $winRect
        }
    } else {
        $found = Find-DshInput $root $winRect
        if ($null -eq $found -and -not $dryRun) {
            Start-Sleep -Milliseconds 160
            $found = Find-DshInput $root $winRect
        }
        if ($null -eq $found -and -not $dryRun) {
            $nav = Ensure-DshChatPage $root $winRect
            if ($nav -ne '') {
                for ($attempt = 0; $attempt -lt 8; $attempt++) {
                    Start-Sleep -Milliseconds 150
                    $found = Find-DshInput $root $winRect
                    if ($null -ne $found) {
                        $found.method = "$($found.method)+$nav"
                        break
                    }
                }
            }
        }
    }

    if ($null -ne $found) {
        if (-not $dryRun) {
            try { $found.el.SetFocus() } catch {}
            if ($clickInput) {
                [WinBridge]::ClickAndRestore($found.pt.x, $found.pt.y)
            }
        }
        return @{
            ok = $true
            target = $target
            hwnd = [int64]$hwnd
            title = [string]$proc.MainWindowTitle
            input_found = $true
            method = [string]$found.method
            click_x = [int]$found.pt.x
            click_y = [int]$found.pt.y
        }
    }

    return @{
        ok = $true
        target = $target
        hwnd = [int64]$hwnd
        title = [string]$proc.MainWindowTitle
        input_found = $false
        method = 'window_only'
    }
}

Write-JsonLine @{ ready = $true }

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $line = $line.Trim()
    if ($line -eq '') { continue }
    try {
        $req = $line | ConvertFrom-Json
        $action = [string]$req.action
        if ($action -eq 'ping') {
            Write-JsonLine @{ ok = $true }
        } elseif ($action -eq 'focus') {
            $res = Handle-Focus $req
            Write-JsonLine $res
        } elseif ($action -eq 'quit') {
            Write-JsonLine @{ ok = $true }
            break
        } else {
            Write-JsonLine @{ ok = $false; reason = 'unknown_action'; action = $action }
        }
    } catch {
        Write-JsonLine @{ ok = $false; reason = 'exception'; detail = $_.Exception.Message }
    }
}
