[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $script:RepoRoot
$script:Evidence = Join-Path $script:RepoRoot "evidence\scenario-runs"
New-Item -ItemType Directory -Force -Path $script:Evidence | Out-Null
$script:TranscriptPath = Join-Path $script:Evidence ("session-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".txt")
try { Start-Transcript -Path $script:TranscriptPath -Force -ErrorAction SilentlyContinue | Out-Null } catch {}

function Set-LabCaseTenant {
    param([Parameter(Mandatory = $true)][ValidatePattern("^[a-z][a-z0-9_-]{0,99}$")][string]$Tenant)

    $envPath = Join-Path $script:RepoRoot ".env.lab"
    if (-not (Test-Path $envPath)) { throw "Không tìm thấy $envPath." }
    $email = "admin+$Tenant@example.invalid"
    $lines = @(Get-Content -Encoding utf8 -LiteralPath $envPath)
    $tenantCount = 0
    $emailCount = 0
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^AUTH_DEV_TENANT_ID=") {
            $lines[$i] = "AUTH_DEV_TENANT_ID=$Tenant"
            $tenantCount++
        } elseif ($lines[$i] -match "^AUTH_DEV_EMAIL=") {
            $lines[$i] = "AUTH_DEV_EMAIL=$email"
            $emailCount++
        }
    }
    if ($tenantCount -ne 1 -or $emailCount -ne 1) {
        throw ".env.lab phải có đúng một dòng AUTH_DEV_TENANT_ID và AUTH_DEV_EMAIL."
    }
    [System.IO.File]::WriteAllLines(
        $envPath, [string[]]$lines, [System.Text.UTF8Encoding]::new($false)
    )

    $backendBind = "127.0.0.1"
    $bindSetting = $lines | Where-Object { $_ -match "^AES_BACKEND_BIND=" } | Select-Object -First 1
    if ($bindSetting) { $backendBind = $bindSetting.Substring("AES_BACKEND_BIND=".Length) }
    if ($backendBind -eq "0.0.0.0") { $backendBind = "127.0.0.1" }
    $backendPort = 18000
    $portSetting = $lines | Where-Object { $_ -match "^AES_BACKEND_PORT=\d+$" } | Select-Object -First 1
    if ($portSetting) { $backendPort = [int]($portSetting -replace "^AES_BACKEND_PORT=", "") }

    docker compose -p aes-lab --env-file .env.lab up -d --force-recreate backend
    if ($LASTEXITCODE -ne 0) { throw "Không nạp được principal lab cho $Tenant." }
    $apiReady = $false
    for ($attempt = 0; $attempt -lt 45; $attempt++) {
        try {
            $null = Invoke-RestMethod -Uri "http://${backendBind}:${backendPort}/api/meta/provider" -TimeoutSec 2
            $apiReady = $true
            break
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    if (-not $apiReady) { throw "Backend chưa sẵn sàng tại $backendBind`:$backendPort." }
    docker compose -p aes-lab --env-file .env.lab exec -T backend `
        python -m scripts.provision_dev_tenant --name "AES Lab $Tenant"
    if ($LASTEXITCODE -ne 0) { throw "Không tạo được tenant/admin ảo $Tenant." }
    Write-Host "Tenant: $Tenant | virtual admin: $email"
}

function Invoke-LabEvidenceCollector {
    param(
        [Parameter(Mandatory = $true)][ValidateSet("telemetry", "probes", "ml")][string]$Action,
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][string]$Phase,
        [Parameter(Mandatory = $true)][string]$Start,
        [Parameter(Mandatory = $true)][string]$End,
        [string]$Technique = "",
        [string]$SourceSystem = "",
        [int]$WaitSeconds = 60
    )

    $from = ([DateTime]::Parse($Start).ToUniversalTime()).ToString("yyyy-MM-ddTHH:mm:ssZ")
    $to = ([DateTime]::Parse($End).ToUniversalTime()).ToString("yyyy-MM-ddTHH:mm:ssZ")
    $cmdArgs = @(
        "compose", "-p", "aes-lab", "--env-file", ".env.lab",
        "exec", "-T", "backend",
        "python", "scripts/lab_attack_ubuntu/collect_phase_evidence.py",
        "--action", $Action,
        "--tenant", $Tenant,
        "--from", $from,
        "--to", $to
    )
    if ($SourceSystem) { $cmdArgs += @("--source-system", $SourceSystem) }
    if ($Action -eq "ml" -and $Technique) { $cmdArgs += @("--techniques", $Technique) }
    if ($Action -eq "telemetry") { $cmdArgs += @("--wait-seconds", "$WaitSeconds") }

    $rawLines = & docker @cmdArgs
    if ($LASTEXITCODE -ne 0) {
        throw "collect_phase_evidence.py ($Action) failed for $Tenant/$Phase."
    }
    $rawJson = ($rawLines -join "`n").Trim()
    $outPath = Join-Path $script:Evidence "$Tenant-$Phase-$Action.json"
    [System.IO.File]::WriteAllText($outPath, $rawJson, [System.Text.UTF8Encoding]::new($false))
    $parsed = $rawJson | ConvertFrom-Json
    return [pscustomobject]@{ Path = $outPath; Data = $parsed }
}

function Wait-LabTelemetry {
    param(
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][string]$Phase,
        [Parameter(Mandatory = $true)][string]$Start,
        [Parameter(Mandatory = $true)][string]$End,
        [Parameter(Mandatory = $true)][string]$SourceSystem,
        [int]$WaitSeconds = 60
    )

    Write-Host "Waiting for telemetry ($SourceSystem) in $Tenant/$Phase (max ${WaitSeconds}s)..."
    $res = Invoke-LabEvidenceCollector -Action "telemetry" -Tenant $Tenant -Phase $Phase `
        -Start $Start -End $End -SourceSystem $SourceSystem -WaitSeconds $WaitSeconds
    $d = $res.Data
    Write-Host "Telemetry [$Phase]: ok=$($d.telemetry_ok), expected_events=$($d.expected_source_events), total=$($d.total_events), wait=$($d.wait_elapsed_ms)ms -> $($res.Path)"
    if (-not $d.telemetry_ok) {
        throw "Không nhận được telemetry ($SourceSystem) cho $Tenant/$Phase sau ${WaitSeconds}s. Kiểm tra Collector rồi chạy lại (INVALID_RUN)."
    }
    return $res
}

function Invoke-LabProbes {
    param(
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][string]$Phase,
        [Parameter(Mandatory = $true)][string]$Start,
        [Parameter(Mandatory = $true)][string]$End,
        [string]$SourceSystem = ""
    )

    $res = Invoke-LabEvidenceCollector -Action "probes" -Tenant $Tenant -Phase $Phase `
        -Start $Start -End $End -SourceSystem $SourceSystem
    $d = $res.Data
    $trig = if ($d.triggered_techniques.Count -gt 0) { $d.triggered_techniques -join "," } else { "none" }
    Write-Host "SQL Probes [$Phase]: triggered=$trig, duration=$($d.total_duration_ms)ms -> $($res.Path)"
    return $res
}

function Invoke-LabMLScore {
    param(
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][string]$Start,
        [Parameter(Mandatory = $true)][string]$End,
        [Parameter(Mandatory = $true)][string]$Technique,
        [Parameter(Mandatory = $true)][string]$SourceSystem,
        [string]$Phase = "scenario"
    )

    $res = Invoke-LabEvidenceCollector -Action "ml" -Tenant $Tenant -Phase $Phase `
        -Start $Start -End $End -Technique $Technique -SourceSystem $SourceSystem
    $d = $res.Data
    $tInfo = $d.per_technique.$Technique
    Write-Host "ML [$Phase/$Technique]: triggered=$($tInfo.triggered), max_score=$($tInfo.max_score), threshold=$($tInfo.threshold), win_scored=$($tInfo.windows_scored), win_trig=$($tInfo.windows_triggered), guardrail_blocked=$($tInfo.guardrail_blocked_count), duration=$($d.duration_ms)ms -> $($res.Path)"
    return $res
}

function Get-LabEnvValue {
    param([Parameter(Mandatory = $true)][string]$Name)

    $envPath = Join-Path $script:RepoRoot ".env.lab"
    $line = Get-Content -Encoding utf8 -LiteralPath $envPath |
        Where-Object { $_ -match "^$([regex]::Escape($Name))=" } |
        Select-Object -First 1
    if (-not $line) { return "" }
    return $line.Substring($Name.Length + 1).Trim()
}

function Invoke-LabApiJson {
    param(
        [Parameter(Mandatory = $true)][string]$Uri,
        [string]$Method = "Get",
        [string]$BodyJson = "",
        [int]$TimeoutSec = 30
    )

    $params = @{
        Uri = $Uri
        Method = $Method
        TimeoutSec = $TimeoutSec
        UseBasicParsing = $true
    }
    if ($BodyJson) {
        $params["ContentType"] = "application/json; charset=utf-8"
        $params["Body"] = [System.Text.Encoding]::UTF8.GetBytes($BodyJson)
    }
    $resp = Invoke-WebRequest @params
    $utf8 = [System.Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray())
    return ($utf8 | ConvertFrom-Json)
}

function Save-LabLLMResult {
    param(
        [Parameter(Mandatory = $true)][object]$Run,
        [Parameter(Mandatory = $true)][string]$Path
    )

    $Run | ConvertTo-Json -Depth 50 |
        Set-Content -Encoding utf8 -LiteralPath $Path
}

function Invoke-LabLLMInvestigation {
    param(
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][string]$Phase,
        [Parameter(Mandatory = $true)][string]$Start,
        [Parameter(Mandatory = $true)][string]$End,
        [switch]$AutoApprove
    )

    $provider = Get-LabEnvValue "LLM_PROVIDER"
    $model = Get-LabEnvValue "LLM_MODEL"
    if (-not $provider -or -not $model) {
        throw "LLM_PROVIDER và LLM_MODEL phải được cấu hình trong .env.lab."
    }

    $backendBind = Get-LabEnvValue "AES_BACKEND_BIND"
    if (-not $backendBind) { $backendBind = "127.0.0.1" }
    if ($backendBind -eq "0.0.0.0") { $backendBind = "127.0.0.1" }
    $backendPortText = Get-LabEnvValue "AES_BACKEND_PORT"
    if (-not $backendPortText) { $backendPortText = "18000" }
    $apiBase = "http://${backendBind}:${backendPortText}"
    $providerInfo = Invoke-RestMethod -Uri "$apiBase/api/meta/provider" -TimeoutSec 15
    if (-not $providerInfo.available) {
        throw "LLM chưa sẵn sàng: $($providerInfo.error). Kiểm tra cấu hình .env.lab."
    }
    $openAiCompatProviders = @("openai_compat", "openai", "deepseek", "gemini", "groq", "ollama", "ollama_cloud", "vllm")
    $providerMatches = ($providerInfo.provider -eq $provider) -or (
        $providerInfo.provider -eq "openai_compat" -and ($openAiCompatProviders -contains $provider.ToLowerInvariant())
    )
    if (-not $providerMatches -or $providerInfo.model -ne $model) {
        throw "LLM đang chạy $($providerInfo.provider)/$($providerInfo.model), nhưng .env.lab yêu cầu $provider/$model. Khởi động lại backend."
    }

    $startUtc = [DateTime]::Parse($Start).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $endUtc = [DateTime]::Parse($End).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $prompt = @"
Phân tích dữ liệu SOC trong khoảng UTC từ $startUtc đến $endUtc.
Hãy dùng truy vấn dữ liệu trong hệ thống, tóm tắt các sự kiện đã quan sát, đánh giá hoạt động là bình thường hay có dấu hiệu bất thường và gắn mã MITRE ATT&CK nếu có bằng chứng. Nêu rõ số lượng, khoảng thời gian và nguồn dữ liệu được dùng; phân biệt không có sự kiện với không đủ telemetry. Không suy diễn ngoài dữ liệu trong cửa sổ này.
"@
    $sessionId = [guid]::NewGuid().ToString()
    $chatBody = @{
        prompt = $prompt.Trim()
        session_id = $sessionId
        language = "vi"
        source_systems = @()
        llm_provider = $provider
        llm_model = $model
    } | ConvertTo-Json -Depth 10

    Write-Host "LLM investigation: provider=$provider model=$model phase=$Phase ($startUtc .. $endUtc)"
    $run = Invoke-LabApiJson -Method Post -Uri "$apiBase/api/chat" -BodyJson $chatBody -TimeoutSec 180
    if (-not $run.run_id) { throw "Chat API không trả run_id; không ghi nhận LLM step thành công." }
    $resultPath = Join-Path $script:Evidence "$Tenant-$Phase-llm.json"
    Save-LabLLMResult $run $resultPath

    if ($run.status -eq "awaiting_approval") {
        Write-Host "LLM đã tạo truy vấn cần duyệt. Run ID: $($run.run_id)"
        Write-Host "SQL dự kiến (đã qua guardrails):"
        Write-Host $run.sql
        if ($AutoApprove) {
            Write-Host "[AutoApprove] Tự động duyệt SQL đã qua 4 lớp guardrail."
            $decision = "DUYET"
        } else {
            $decision = Read-Host "Đọc SQL; nhập DUYET để cho chạy, hoặc từ chối để ghi kết quả không chạy"
        }
        if ($decision -ceq "DUYET") {
            $approval = Invoke-LabApiJson -Method Post `
                -Uri "$apiBase/api/runs/$($run.run_id)/approve" `
                -BodyJson '{"edited_sql":null}' -TimeoutSec 30
            if ($approval.status -ne "executing") {
                throw "API không xác nhận trạng thái executing cho run $($run.run_id)."
            }
            $terminal = @("done", "failed", "rejected", "needs_clarification")
            for ($attempt = 0; $attempt -lt 180; $attempt++) {
                Start-Sleep -Seconds 2
                $run = Invoke-LabApiJson -Uri "$apiBase/api/runs/$($run.run_id)" -TimeoutSec 30
                if ($run.status -in $terminal) { break }
            }
            if ($run.status -notin $terminal) {
                Save-LabLLMResult $run $resultPath
                throw "LLM run $($run.run_id) chưa kết thúc sau 6 phút; có thể mở lại trong UI."
            }
        } else {
            $rejectJson = @{ reason = "Operator did not approve the lab query" } | ConvertTo-Json
            $run = Invoke-LabApiJson -Method Post `
                -Uri "$apiBase/api/runs/$($run.run_id)/reject" `
                -BodyJson $rejectJson `
                -TimeoutSec 30
        }
    }

    Save-LabLLMResult $run $resultPath
    Write-Host "LLM result JSON: $resultPath"
    Write-Host "LLM status=$($run.status), run_id=$($run.run_id), calls=$($run.llm.calls)"
    if ($run.answer.answer) { Write-Host "[Narrator] $($run.answer.answer)" }
    if ($run.assessment) {
        Write-Host "[Security Agent] technique=$($run.assessment.technique_id), confidence=$($run.assessment.confidence), severity=$($run.assessment.severity)"
        if ($run.assessment.summary) { Write-Host "  Summary: $($run.assessment.summary)" }
    }
    if ($run.status -eq "failed") {
        throw "LLM investigation failed; inspect $resultPath."
    }
    if ($run.status -ne "done") {
        throw "LLM investigation ended with status '$($run.status)'; inspect $resultPath before continuing."
    }
}

function Sync-UbuntuLabCollector {
    param(
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][ValidateSet("zeek_conn", "sshd_auth")][string]$SourceSystem,
        [Parameter(Mandatory = $true)][string]$Target,
        [Parameter(Mandatory = $true)][string]$SshUser,
        [string]$SshKey = "",
        [string]$HostName = "ubuntu-lab-target"
    )

    $backendBind = Get-LabEnvValue "AES_BACKEND_BIND"
    if (-not $backendBind -or $backendBind -eq "0.0.0.0") { $backendBind = "127.0.0.1" }
    $backendPort = Get-LabEnvValue "AES_BACKEND_PORT"
    if (-not $backendPort) { $backendPort = "18000" }
    $apiBase = "http://${backendBind}:${backendPort}"
    $collectorUrl = Get-LabEnvValue "NEXT_PUBLIC_API_GATEWAY_URL"
    if (-not $collectorUrl) { $collectorUrl = $apiBase }

    # 1. Provision a fresh collector token for this tenant + source_system
    $provBody = @{
        source_key = $SourceSystem
        collector_key = "ubuntu-lab-$SourceSystem"
        host_name = $HostName
        os_name = "ubuntu-linux"
        expected_interval_sec = 60
    } | ConvertTo-Json
    $prov = Invoke-RestMethod -Method Post -Uri "$apiBase/api/collectors/provision" `
        -ContentType "application/json" -Body $provBody -TimeoutSec 15
    if (-not $prov.token) {
        throw "Không cấp được token collector cho $Tenant/$SourceSystem."
    }

    # Also grab an enroll code in case the service isn't installed yet on Ubuntu
    $enroll = Invoke-RestMethod -Method Post -Uri "$apiBase/api/collectors/enroll-codes" -TimeoutSec 15

    $envFile = if ($SourceSystem -eq "zeek_conn") { "/etc/aes-collector/zeek_conn.env" } else { "/etc/aes-collector/collector.env" }
    $svcName = if ($SourceSystem -eq "zeek_conn") { "aes-collector-zeek" } else { "aes-collector" }
    $installExtra = if ($SourceSystem -eq "zeek_conn") { "--source zeek_conn --zeek-log-file /opt/zeek/logs/current/conn.log" } else { "--source sshd_auth" }

    $zeekGuard = ""
    if ($SourceSystem -eq "zeek_conn") {
        $zeekGuard = @'
if [ -x /opt/zeek/bin/zeekctl ]; then
  if ! sudo /opt/zeek/bin/zeekctl status 2>/dev/null | grep -q "running"; then
    echo "[AES] Zeek is not running — starting via zeekctl deploy..."
    sudo /opt/zeek/bin/zeekctl deploy >/dev/null
  fi
  sudo setfacl -m u:aes-collector:rx /opt/zeek/logs /opt/zeek/logs/current 2>/dev/null || true
  sudo setfacl -d -m u:aes-collector:rX /opt/zeek/logs/current 2>/dev/null || true
fi
'@
    }

    # 2. Push token (or auto-install if missing/incomplete) via SSH while preserving state.json
    $unitFile = "/etc/systemd/system/$svcName.service"
    $remoteScript = @"
set -e
$zeekGuard
if [ ! -f "$envFile" ] || [ ! -d "/opt/aes-collector" ] || [ ! -f "$unitFile" ]; then
  echo "[AES] Installing collector ($SourceSystem) on Ubuntu..."
  curl -fsSL "$collectorUrl/api/collectors/install.sh" | sudo bash -s -- --url "$collectorUrl" --code "$($enroll.code)" $installExtra
fi
sudo python3 - "$envFile" "$collectorUrl" "$($prov.token)" <<'PY'
import sys, pathlib
p, url, tok = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
out, seen_url, seen_tok = [], False, False
for line in lines:
    if line.startswith("AES_URL="):
        out.append(f"AES_URL={url}"); seen_url = True
    elif line.startswith("AES_COLLECTOR_TOKEN="):
        out.append(f"AES_COLLECTOR_TOKEN={tok}"); seen_tok = True
    else:
        out.append(line)
if not seen_url: out.append(f"AES_URL={url}")
if not seen_tok: out.append(f"AES_COLLECTOR_TOKEN={tok}")
p.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
sudo systemctl restart "$svcName"
sleep 2
sudo systemctl is-active "$svcName"
"@

    $lfScript = $remoteScript.Replace("`r`n", "`n").Replace("`r", "")
    $b64Script = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($lfScript))

    $sshArgs = @("-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=10")
    if ($SshKey -and (Test-Path -LiteralPath $SshKey)) {
        $sshArgs += @("-i", $SshKey)
    }
    $sshArgs += @("$SshUser@$Target", "echo $b64Script | base64 -d | bash")

    Write-Host "Syncing Collector ($SourceSystem -> $Tenant) on $SshUser@$Target via SSH..."
    & ssh @sshArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Không thể tự động cập nhật Collector qua SSH tới $SshUser@$Target."
    }
    Write-Host "Collector $svcName đã chuyển sang tenant $Tenant và đang hoạt động (giữ nguyên state.json)."
}

function Export-LabE2EScores {
    param(
        [string]$EvidenceDir = $script:Evidence
    )

    uv run python scripts\lab_attack_ubuntu\collect_e2e_scores.py --evidence-dir $EvidenceDir
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Không thể xuất bảng tổng hợp E2E từ $EvidenceDir."
    }
}

function Invoke-UbuntuScenario {
    param(
        [string]$Tenant = "",
        [Parameter(Mandatory = $true)][ValidateSet(
            "t1046_many_ports", "t1046_many_hosts", "t1046_failed_burst",
            "t1046_volume_spike", "t1046_baseline_dev",
            "t1110_single_ip", "t1110_single_account", "t1110_password_spray",
            "t1110_rate_spike", "t1110_fail_then_success",
            "t1078_new_ip", "t1078_off_hours", "t1078_many_ips",
            "t1078_activity_burst", "t1078_fail_then_ok"
        )][string]$Scenario,
        [Parameter(Mandatory = $true)][ValidateSet("T1046", "T1110", "T1078")][string]$Technique,
        [Parameter(Mandatory = $true)][ValidateSet("zeek_conn", "sshd_auth")][string]$SourceSystem,
        [Parameter(Mandatory = $true)][string]$Target,
        [Parameter(Mandatory = $true)][string]$PrivateKey,
        [string]$UbuntuSshUser = "",
        [string]$UbuntuSshKey = "",
        [switch]$AutoApprove,
        [switch]$SkipLLM,
        [int]$WaitIngestSeconds = 60,
        [int]$BaselineMinutes = 3
    )

    if (-not $Tenant) {
        $rand = [guid]::NewGuid().ToString("N").Substring(0, 4)
        $stamp = Get-Date -Format "MMddHHmm"
        $Tenant = "lab_${Scenario}_${stamp}_${rand}"
    }

    if (-not (Test-Path -LiteralPath $PrivateKey)) { throw "Không tìm thấy private key: $PrivateKey" }
    $expectedSource = if ($Technique -eq "T1110") { "sshd_auth" } else { "zeek_conn" }
    if ($SourceSystem -ne $expectedSource) {
        throw "$Technique cần source system '$expectedSource', không phải '$SourceSystem'."
    }

    Set-LabCaseTenant -Tenant $Tenant
    if ($UbuntuSshUser) {
        Sync-UbuntuLabCollector -Tenant $Tenant -SourceSystem $SourceSystem `
            -Target $Target -SshUser $UbuntuSshUser -SshKey $UbuntuSshKey
        if ($Technique -eq "T1078" -and $SourceSystem -eq "zeek_conn") {
            # T1078 ML needs zeek_conn flow features, while probe_t1078 & Security Agent need sshd_auth.
            Sync-UbuntuLabCollector -Tenant $Tenant -SourceSystem "sshd_auth" `
                -Target $Target -SshUser $UbuntuSshUser -SshKey $UbuntuSshKey
        }
    } else {
        Write-Host "Trong UI http://localhost:15173/collectors, cấu hình Collector cho $Tenant."
        [void](Read-Host "Nhấn Enter sau khi Collector online và dữ liệu vào đúng tenant")
    }

    # ── Phase 1: Baseline ──────────────────────────────────────────────
    $baselinePath = Join-Path $script:Evidence "$Tenant-baseline.json"
    uv run python scripts\lab_attack_ubuntu\run_ubuntu_lab_attack.py `
        --target $Target `
        --authorized-key $PrivateKey `
        --baseline-minutes $BaselineMinutes `
        --scenarios baseline `
        --manifest $baselinePath
    if ($LASTEXITCODE -ne 0) { throw "Baseline runner failed for $Tenant." }

    $baselineManifest = Get-Content -Raw -Encoding utf8 $baselinePath | ConvertFrom-Json
    $baseline = $baselineManifest.scenarios | Where-Object { $_.name -eq "baseline" } | Select-Object -First 1
    if (-not $baseline -or $baseline.status -ne "ok") {
        throw "Baseline manifest không hợp lệ: $baselinePath"
    }
    Write-Host "Baseline manifest: $baselinePath"
    Wait-LabTelemetry -Tenant $Tenant -Phase "baseline" `
        -Start $baseline.started_at -End $baseline.finished_at `
        -SourceSystem $SourceSystem -WaitSeconds $WaitIngestSeconds | Out-Null
    $probeSource = if ($Technique -eq "T1078") { "" } else { $SourceSystem }
    Invoke-LabProbes -Tenant $Tenant -Phase "baseline" `
        -Start $baseline.started_at -End $baseline.finished_at `
        -SourceSystem $probeSource | Out-Null
    Invoke-LabMLScore -Tenant $Tenant -Phase "baseline" `
        -Start $baseline.started_at -End $baseline.finished_at `
        -Technique $Technique -SourceSystem $SourceSystem | Out-Null
    if (-not $SkipLLM) {
        Invoke-LabLLMInvestigation -Tenant $Tenant -Phase "baseline" `
            -Start $baseline.started_at -End $baseline.finished_at -AutoApprove:$AutoApprove
    }

    # ── Phase 2: Scenario ──────────────────────────────────────────────
    $scenarioPath = Join-Path $script:Evidence "$Tenant-scenario.json"
    uv run python scripts\lab_attack_ubuntu\run_ubuntu_lab_attack.py `
        --target $Target `
        --authorized-key $PrivateKey `
        --multi-ip `
        --scenarios $Scenario `
        --manifest $scenarioPath
    if ($LASTEXITCODE -ne 0) { throw "Scenario runner failed for $Scenario ($Tenant)." }

    $scenarioManifest = Get-Content -Raw -Encoding utf8 $scenarioPath | ConvertFrom-Json
    $case = $scenarioManifest.scenarios | Where-Object { $_.name -eq $Scenario } | Select-Object -First 1
    if (-not $case -or $case.status -ne "ok") {
        throw "Scenario status không hợp lệ trong manifest: $scenarioPath"
    }
    Write-Host "Scenario manifest: $scenarioPath"
    Wait-LabTelemetry -Tenant $Tenant -Phase "scenario" `
        -Start $case.started_at -End $case.finished_at `
        -SourceSystem $SourceSystem -WaitSeconds $WaitIngestSeconds | Out-Null
    $probeSource = if ($Technique -eq "T1078") { "" } else { $SourceSystem }
    Invoke-LabProbes -Tenant $Tenant -Phase "scenario" `
        -Start $case.started_at -End $case.finished_at `
        -SourceSystem $probeSource | Out-Null
    Invoke-LabMLScore -Tenant $Tenant -Phase "scenario" `
        -Start $case.started_at -End $case.finished_at `
        -Technique $Technique -SourceSystem $SourceSystem | Out-Null
    if (-not $SkipLLM) {
        Invoke-LabLLMInvestigation -Tenant $Tenant -Phase "scenario" `
            -Start $case.started_at -End $case.finished_at -AutoApprove:$AutoApprove
    }

    # ── Auto-export E2E summary (CSV + Markdown) ───────────────────────
    Export-LabE2EScores
}

function Invoke-WindowsLabScript {
    param([Parameter(Mandatory = $true)][string]$Scenario)

    $scriptPath = Join-Path $script:RepoRoot "scripts\lab_attack_ubuntu\run_windows_auth_lab.ps1"
    $output = & $scriptPath -Scenario $Scenario 2>&1
    $output | ForEach-Object { Write-Host $_ }
    if (($output -join "`n") -notmatch "Windows Auth Lab Telemetry Complete") {
        throw "Windows runner không hoàn tất scenario $Scenario."
    }
}

function Invoke-WindowsScenario {
    param(
        [Parameter(Mandatory = $true)][string]$Tenant,
        [Parameter(Mandatory = $true)][ValidateSet(
            "t1110_single_ip", "t1110_single_account", "t1110_password_spray",
            "t1110_rate_spike", "t1110_fail_then_success",
            "t1078_baseline_valid", "t1078_off_hours_check",
            "t1078_activity_burst", "t1078_fail_then_ok"
        )][string]$Scenario,
        [Parameter(Mandatory = $true)][ValidateSet("T1110", "T1078")][string]$Technique
    )

    Set-LabCaseTenant -Tenant $Tenant
    Write-Host "Cấu hình Collector winsec_logon cho $Tenant trong UI."
    [void](Read-Host "Nhấn Enter sau khi Collector online")

    if ($Scenario -ne "t1078_baseline_valid") {
        $warmStart = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
        Invoke-WindowsLabScript -Scenario "t1078_baseline_valid"
        $warmEnd = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
        $warmPath = Join-Path $script:Evidence "$Tenant-warmup.json"
        [pscustomobject]@{
            tenant = $Tenant; scenario = "t1078_baseline_valid"
            started_at_utc = $warmStart; finished_at_utc = $warmEnd
        } | ConvertTo-Json | Set-Content -Encoding utf8 $warmPath
        [void](Read-Host "Xác nhận warm-up đã ingest; nhấn Enter để chấm baseline")
        Invoke-LabMLScore $Tenant $warmStart $warmEnd $Technique "winsec_logon"
        Invoke-LabLLMInvestigation $Tenant "baseline" $warmStart $warmEnd
        [void](Read-Host "Ghi điểm ML/LLM baseline; nhấn Enter để chạy $Scenario")
    }

    $started = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
    Invoke-WindowsLabScript -Scenario $Scenario
    $finished = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
    $scenarioPath = Join-Path $script:Evidence "$Tenant-scenario.json"
    [pscustomobject]@{
        tenant = $Tenant; scenario = $Scenario; technique = $Technique
        source_system = "winsec_logon"
        started_at_utc = $started; finished_at_utc = $finished
    } | ConvertTo-Json | Set-Content -Encoding utf8 $scenarioPath
    [void](Read-Host "Xác nhận scenario đã ingest; nhấn Enter để chấm điểm")
    Invoke-LabMLScore $Tenant $started $finished $Technique "winsec_logon"
    $phase = if ($Scenario -eq "t1078_baseline_valid") { "baseline" } else { "scenario" }
    Invoke-LabLLMInvestigation $Tenant $phase $started $finished
}

function Stop-LabScenarioSession {
    Stop-Transcript | Out-Null
    Write-Host "Transcript saved to $script:TranscriptPath"
}
