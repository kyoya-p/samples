# Generate self-signed TLS certificate for HTTPS port 8504 (for Android Chrome LAN camera access)
$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
$CertsDir = Join-Path $RootDir "certs"
New-Item -ItemType Directory -Force -Path $CertsDir | Out-Null

$CrtFile = Join-Path $CertsDir "server.crt"
$KeyFile = Join-Path $CertsDir "server.key"
$CfgFile = Join-Path $CertsDir "openssl_san.cnf"

$LanIp = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown"
} | Select-Object -First 1 -ExpandProperty IPAddress)
if (-not $LanIp) { $LanIp = "127.0.0.1" }

@"
[req]
default_bits       = 2048
prompt             = no
default_md         = sha256
distinguished_name = dn
x509_extensions    = v3_req

[dn]
CN = BSCardScouter-Local

[v3_req]
subjectAltName = @alt_names

[alt_names]
DNS.1 = localhost
IP.1  = 127.0.0.1
IP.2  = $LanIp
"@ | Set-Content -Encoding ASCII -Path $CfgFile

mise x conda:openssl@3.5.7 -- openssl req -x509 -nodes -days 365 `
    -newkey rsa:2048 `
    -keyout $KeyFile `
    -out $CrtFile `
    -config $CfgFile

Write-Host "Generated self-signed TLS cert for 127.0.0.1 and $LanIp at $CertsDir"
