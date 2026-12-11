# Cài AI Event Search collector thành tác vụ nền trên Windows: chạy bằng tài khoản SYSTEM,
# tự khởi động cùng máy. Không cần cài Python hay chép thư mục: script tự tải Python riêng
# (bản nhúng, chỉ agent dùng) và mã agent từ máy chủ.
#
# Chạy trong PowerShell "Run as administrator" (lệnh lấy từ trang Thu log liên tục):
#   & ([scriptblock]::Create((irm https://server/api/collectors/install.ps1))) -Url https://server -Code <mã cài đặt>
#   & ([scriptblock]::Create((irm https://server/api/collectors/install.ps1))) -Url https://server -Uninstall
#
# -Code: mã cài đặt (24 giờ, nhiều máy) — agent tự báo tên máy và nhận token riêng.
# -Token: token máy cấp sẵn (cách cũ). Chạy lại không kèm mã/token = cập nhật, dùng token đã lưu.
param(
    [string]$Url = "",
    [string]$Token = "",
    [string]$Code = "",
    [string]$Backfill = "24h",
    [string]$Source = "winsec_logon",
    [switch]$Uninstall
)

$AppDir   = Join-Path $env:ProgramFiles "AESCollector"
$PyDir    = Join-Path $AppDir "python"
$PyExe    = Join-Path $PyDir "python.exe"
$DataDir  = Join-Path $env:ProgramData "AESCollector"

switch ($Source) {
    "winsec_logon" {
        $TaskName = "AES Collector"
        $ConfFile = Join-Path $DataDir "collector.env"
        $StateDir = Join-Path $DataDir "state"
        $LogFile  = Join-Path $DataDir "logs\agent.log"
        $TaskDesc = "AI Event Search: gửi log đăng nhập Windows về máy chủ"
    }
    "win_network" {
        $TaskName = "AES Collector Network"
        $ConfFile = Join-Path $DataDir "win_network.env"
        $StateDir = Join-Path $DataDir "state-network"
        $LogFile  = Join-Path $DataDir "logs\agent-network.log"
        $TaskDesc = "AI Event Search: gửi log kết nối mạng Windows (5156/5157) về máy chủ"
    }
    default {
        Write-Host "[LOI] -Source phải là winsec_logon hoặc win_network" -ForegroundColor Red
        throw "AES_FAIL"
    }
}

# Python bản nhúng (embeddable) chính thức của python.org; kiểm SHA-256 trước khi dùng.
$PyVersion = "3.12.10"
$PyBuilds = @{
    "AMD64" = @{ File = "python-$PyVersion-embed-amd64.zip"; Sha256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3" }
    "ARM64" = @{ File = "python-$PyVersion-embed-arm64.zip"; Sha256 = "3065efc3d382d1cda66757ac71ade11904fa6e350f5a97eb74811acd71ba5532" }
}

function Step($m) { Write-Host "-> $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "[OK] $m" -ForegroundColor Green }
# Không dùng `exit`: lệnh chạy dạng scriptblock, `exit` sẽ đóng luôn cửa sổ PowerShell
# và người dùng không kịp đọc lỗi.
function Fail($m) { Write-Host "[LOI] $m" -ForegroundColor Red; throw "AES_FAIL" }

function Stop-Agent {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($task) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
    }
    return $task
}

function Get-Download($from, $to) {
    try {
        Invoke-WebRequest -Uri $from -OutFile $to -UseBasicParsing
    } catch {
        Fail "Không tải được $from ($($_.Exception.Message)). Kiểm tra kết nối mạng."
    }
}

function Install-Python {
    $arch = $env:PROCESSOR_ARCHITECTURE
    if ($env:PROCESSOR_ARCHITEW6432) { $arch = $env:PROCESSOR_ARCHITEW6432 }
    $build = $PyBuilds[$arch]
    if (-not $build) { Fail "Chưa hỗ trợ Windows $arch (cần bản 64-bit)." }
    $marker = Join-Path $PyDir "aes-python-version.txt"
    if ((Test-Path $PyExe) -and (Test-Path $marker) -and ((Get-Content $marker) -eq $PyVersion)) {
        Ok "Python riêng cho agent đã có ($PyVersion)"
        return
    }
    Step "Tải Python riêng cho agent ($PyVersion, khoảng 11 MB)"
    $zip = Join-Path $env:TEMP $build.File
    Get-Download "https://www.python.org/ftp/python/$PyVersion/$($build.File)" $zip
    $hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower()
    if ($hash -ne $build.Sha256) { Remove-Item $zip -Force; Fail "File Python tải về bị sai (SHA-256 không khớp). Hãy chạy lại lệnh." }
    Remove-Item -Recurse -Force $PyDir -ErrorAction SilentlyContinue
    Expand-Archive -Path $zip -DestinationPath $PyDir -Force
    Remove-Item $zip -Force
    # Bản nhúng chỉ tìm module theo file ._pth: thêm ".." để thấy gói `collector` ở $AppDir.
    $pth = Get-ChildItem $PyDir -Filter "python*._pth" | Select-Object -First 1
    $zipName = ($pth.BaseName) + ".zip"
    Set-Content -Path $pth.FullName -Value @($zipName, ".", "..") -Encoding ASCII
    Set-Content -Path $marker -Value $PyVersion -Encoding ASCII
    Ok "Đã cài Python riêng vào $PyDir"
}

function Get-AgentSource($server) {
    # Chạy từ file trong thư mục mã nguồn (bản phát triển) thì dùng luôn mã tại chỗ.
    if ($PSScriptRoot) {
        $local = Split-Path -Parent $PSScriptRoot
        if (Test-Path (Join-Path $local "agent.py")) { return $local }
    }
    Step "Tải mã agent từ máy chủ"
    $tmp = Join-Path $env:TEMP ("aes-agent-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $zip = Join-Path $tmp "agent.zip"
    Get-Download "$server/api/collectors/agent.zip" $zip
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    $src = Join-Path $tmp "collector"
    if (-not (Test-Path (Join-Path $src "agent.py"))) { Fail "Gói agent tải về không hợp lệ." }
    return $src
}

function Main {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"        # thanh tiến trình làm tải chậm hẳn trên PowerShell 5.1
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $isAdmin) {
        Fail "Cần quyền Administrator. Bấm Start, gõ PowerShell, chuột phải chọn 'Run as administrator' rồi chạy lại lệnh."
    }

    if ($Uninstall) {
        Step "Gỡ collector ($TaskName)"
        if (Stop-Agent) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false }
        Remove-Item -Force $ConfFile, $LogFile -ErrorAction SilentlyContinue
        Remove-Item -Recurse -Force $StateDir -ErrorAction SilentlyContinue
        $other = Get-ScheduledTask -TaskName "AES Collector*" -ErrorAction SilentlyContinue
        if (-not $other) {
            Remove-Item -Recurse -Force $AppDir, $DataDir -ErrorAction SilentlyContinue
        }
        Ok "Đã gỡ tác vụ $TaskName."
        return
    }

    # Bản sao cục bộ: biến param nằm ở scope ngoài, gán trong hàm sẽ không cập nhật được.
    $u = $Url; $t = $Token
    # Cập nhật: dùng lại URL/token cũ nếu không truyền.
    if (Test-Path $ConfFile) {
        foreach ($line in Get-Content $ConfFile) {
            if (-not $u -and $line -match '^AES_URL=(.+)$')             { $u = $Matches[1] }
            if (-not $t -and $line -match '^AES_COLLECTOR_TOKEN=(.+)$') { $t = $Matches[1] }
        }
    }
    if (-not $u)     { Fail "Thiếu -Url (địa chỉ máy chủ). Hãy sao chép lại lệnh từ trang Thu log liên tục." }
    if (-not $t -and -not $Code) { Fail "Thiếu mã cài đặt. Hãy sao chép lại lệnh từ trang Thu log liên tục." }
    if ($u -notmatch '^https?://') { Fail "-Url phải bắt đầu bằng http:// hoặc https://" }
    $u = $u.TrimEnd('/')

    $src = Get-AgentSource $u
    Install-Python
    Stop-Agent | Out-Null

    Step "Cài mã agent vào $AppDir"
    New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "collector") | Out-Null
    Remove-Item -Force (Join-Path $AppDir "collector\*.py") -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $src "*.py") (Join-Path $AppDir "collector")
    Remove-Item -Recurse -Force (Join-Path $AppDir "venv") -ErrorAction SilentlyContinue   # bản cài cũ (cần httpx)

    Step "Ghi cấu hình $ConfFile"
    New-Item -ItemType Directory -Force -Path $DataDir, $StateDir, (Split-Path $LogFile) | Out-Null
    # Chỉ SYSTEM (S-1-5-18) và Administrators (S-1-5-32-544) được đọc: file chứa token.
    # Dùng SID để chạy đúng cả trên Windows tiếng Việt (tên nhóm khác nhau theo ngôn ngữ).
    & icacls $DataDir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "Không đặt được quyền cho $DataDir" }
    $envLines = @(
        "# Do install.ps1 tạo. Sửa xong: chạy lại lệnh cài hoặc khởi động lại máy",
        "AES_URL=$u",
        $(if ($t) { "AES_COLLECTOR_TOKEN=$t" } else { "# AES_COLLECTOR_TOKEN do bước đăng ký máy ghi vào" }),
        "AES_SOURCE=$Source",
        "AES_STATE_DIR=$StateDir",
        "AES_LOG_FILE=$LogFile",
        "AES_BACKFILL=$Backfill"
    )
    if ($Source -eq "win_network") {
        $envLines += "AES_WIN_NET_SKIP_LOOPBACK=1"
        $audit = (& auditpol /get /subcategory:"{0CCE9226-69AE-11D9-BED3-505054503030}" 2>&1) -join " "
        if ($audit -match "No Auditing") {
            Write-Host "[CANH BAO] Audit 'Filtering Platform Connection' (5156/5157) dang tat." -ForegroundColor Yellow
            Write-Host '           De ghi log ket noi mang, chay: auditpol /set /subcategory:"{0CCE9226-69AE-11D9-BED3-505054503030}" /success:enable /failure:enable' -ForegroundColor Yellow
        }
    }
    $envLines | Set-Content -Path $ConfFile -Encoding UTF8

    $ErrorActionPreference = "Continue"     # agent ghi log ra stderr; không coi đó là lỗi
    if ($Code) {
        Step "Đăng ký máy $env:COMPUTERNAME với máy chủ"
        & $PyExe -m collector.agent --config $ConfFile --enroll $Code
        if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = "Stop"; Fail "Không đăng ký được máy (xem lỗi ở trên)." }
    }

    Step "Chạy thử một chu kỳ (kết nối máy chủ + đọc Security log)"
    & $PyExe -m collector.agent --config $ConfFile --once
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($code -ne 0) { Fail "Chạy thử thất bại (xem lỗi ở trên). Kiểm tra địa chỉ máy chủ và token." }

    Step "Đăng ký tác vụ nền '$TaskName'"
    $action = New-ScheduledTaskAction -Execute $PyExe `
        -Argument "-m collector.agent --config `"$ConfFile`"" -WorkingDirectory $AppDir
    # Khởi động cùng máy; thêm trigger lặp 5 phút để tự chạy lại nếu agent bị tắt
    # (IgnoreNew: đang chạy thì không mở bản thứ hai).
    $atStartup = New-ScheduledTaskTrigger -AtStartup
    $watchdog  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes 5)
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $settings  = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($atStartup, $watchdog) `
        -Principal $principal -Settings $settings `
        -Description $TaskDesc -Force | Out-Null
    Start-ScheduledTask -TaskName $TaskName
    Start-Sleep -Seconds 3
    if ((Get-ScheduledTask -TaskName $TaskName).State -ne "Running") {
        Fail "Tác vụ nền không chạy. Xem log: $LogFile"
    }

    Write-Host ""
    Ok "Đã cài xong. Agent chạy nền và tự khởi động cùng máy - bạn có thể đóng cửa sổ này."
    Write-Host "   Xem trạng thái trên trang Thu log liên tục."
    Write-Host "   Log agent: $LogFile"
}

try { Main } catch { if ("$_" -ne "AES_FAIL") { Write-Host "[LOI] $_" -ForegroundColor Red } }
