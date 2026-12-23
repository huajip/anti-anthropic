-- claude-block (2026-12-21): HTTP 403 + notice page for Claude / Anthropic crawlers.
local DIR = "/etc/nginx/claude-block/"

local bit = require "bit"
local band, bor, lshift, rshift = bit.band, bit.bor, bit.lshift, bit.rshift

local CF = {
    "173.245.48.0/20",
    "103.21.244.0/22",
    "103.22.200.0/22",
    "103.31.4.0/22",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.93.240.0/20",
    "188.114.96.0/20",
    "197.234.240.0/22",
    "198.41.128.0/17",
    "162.158.0.0/15",
    "104.16.0.0/13",
    "104.24.0.0/14",
    "172.64.0.0/13",
    "131.0.72.0/22",
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f248::/32",
}
local ANTHROPIC = {
    "34.152.124.140/32",
    "34.153.21.190/32",
    "34.162.27.34/32",
    "34.162.86.102/32",
    "34.162.90.102/32",
    "34.162.111.78/32",
    "34.162.153.71/32",
    "34.162.191.81/32",
    "34.162.230.222/32",
    "34.162.244.71/32",
    "34.186.252.4/32",
    "136.79.143.251/32",
    "136.83.20.215/32",
    "153.61.208.0/20",
    "160.79.104.0/21",
    "209.249.57.0/24",
    "216.73.216.0/22",
    "2607:6bc0::/48",
    "2607:6bc0:11::/48",
}
-- Claude-Agent prefixes from https://claude.com/.well-known/sail.
-- scripts/update-sail-ips.py regenerates this block and data/sail-ips.txt.
-- At runtime the file next to this script is preferred when it is present.
local SAIL = {
    -- BEGIN sail-ips
    "34.27.226.157/32",
    "34.28.61.235/32",
    "34.29.102.120/32",
    "34.29.203.212/32",
    "34.31.25.14/32",
    "34.31.137.78/32",
    "34.42.69.222/32",
    "34.44.223.19/32",
    "34.46.30.34/32",
    "34.55.36.247/32",
    "34.57.207.183/32",
    "34.58.66.81/32",
    "34.59.145.199/32",
    "34.59.182.128/32",
    "34.60.73.195/32",
    "34.61.163.125/32",
    "34.61.190.66/32",
    "34.63.68.49/32",
    "34.66.140.38/32",
    "34.66.255.143/32",
    "34.67.187.248/32",
    "34.68.65.207/32",
    "34.68.82.238/32",
    "34.68.107.159/32",
    "34.69.31.131/32",
    "34.70.177.231/32",
    "34.70.237.116/32",
    "34.71.48.211/32",
    "34.71.122.171/32",
    "34.71.184.131/32",
    "34.72.159.41/32",
    "34.72.182.152/32",
    "34.121.187.210/32",
    "34.122.81.133/32",
    "34.123.121.245/32",
    "34.123.136.126/32",
    "34.123.155.247/32",
    "34.132.87.226/32",
    "34.135.170.31/32",
    "34.171.207.92/32",
    "34.173.160.231/32",
    "35.192.5.137/32",
    "35.192.250.119/32",
    "35.193.153.136/32",
    "35.202.185.39/32",
    "35.223.1.109/32",
    "35.224.193.113/32",
    "35.225.109.0/32",
    "35.238.4.124/32",
    "35.238.18.75/32",
    "35.238.220.6/32",
    "35.253.47.110/32",
    "104.155.151.33/32",
    "104.197.132.70/32",
    "104.197.251.118/32",
    "136.71.21.147/32",
    "136.111.126.195/32",
    "136.112.51.247/32",
    "136.112.162.37/32",
    "136.112.250.199/32",
    "136.113.65.222/32",
    "136.113.104.86/32",
    "136.114.50.187/32",
    "136.114.243.224/32",
    "136.115.198.245/32",
    "153.61.208.16/32",
    "153.61.208.64/26",
    "153.61.208.128/27",
    -- END sail-ips
}
local BASE_UA_TOKENS = { "claudeb" .. "ot", "claude-web", "claude-user", "claude-searchbot", "anthropic-ai" }

-- Claude-Agent switch, read from settings.lua next to this file.
-- Defaults to true when settings.lua is missing or cannot be read.
local function block_claude_agent_enabled()
    local chunk = loadfile(DIR .. "settings.lua")
    if not chunk then return true end
    local ok, settings = pcall(chunk)
    if ok and type(settings) == "table" and settings.block_claude_agent == false then
        return false
    end
    return true
end
local BLOCK_CLAUDE_AGENT = block_claude_agent_enabled()

local UA_TOKENS = {}
for _, tok in ipairs(BASE_UA_TOKENS) do UA_TOKENS[#UA_TOKENS + 1] = tok end
if BLOCK_CLAUDE_AGENT then UA_TOKENS[#UA_TOKENS + 1] = "claude-agent" end

local ROBOTS_ADD = "\nUser-agent: ClaudeBot\nDisallow: /\n\nUser-agent: Claude-Web\nDisallow: /\n\nUser-agent: Claude-User\nDisallow: /\n\nUser-agent: Claude-SearchBot\nDisallow: /\n\nUser-agent: anthropic-ai\nDisallow: /\n\nUser-agent: Claude-Agent\nDisallow: /\n"

local function parse_ipv4(s)
    local a, b, c, d = s:match("^(%d+)%.(%d+)%.(%d+)%.(%d+)$")
    if not a then return nil end
    a, b, c, d = tonumber(a), tonumber(b), tonumber(c), tonumber(d)
    if a > 255 or b > 255 or c > 255 or d > 255 then return nil end
    return { a * 16777216 + b * 65536 + c * 256 + d }
end

local function split(s, sep)
    local t = {}
    for part in (s .. sep):gmatch("(.-)" .. sep) do t[#t + 1] = part end
    return t
end

local function parse_ipv6(s)
    if not s:find(":", 1, true) then return nil end
    s = s:gsub("%%.*$", "")
    -- embedded IPv4 tail
    local v4 = s:match(":(%d+%.%d+%.%d+%.%d+)$")
    if v4 then
        local p = parse_ipv4(v4)
        if not p then return nil end
        local n = p[1]
        s = s:sub(1, #s - #v4) .. string.format("%x:%x", math.floor(n / 65536), n % 65536)
    end
    local head, tail = s:match("^(.-)::(.*)$")
    local groups = {}
    if head then
        local h = head == "" and {} or split(head, ":")
        local t = tail == "" and {} or split(tail, ":")
        if #h + #t > 7 then return nil end
        for _, g in ipairs(h) do groups[#groups + 1] = g end
        for _ = 1, 8 - #h - #t do groups[#groups + 1] = "0" end
        for _, g in ipairs(t) do groups[#groups + 1] = g end
    else
        groups = split(s, ":")
        if #groups ~= 8 then return nil end
    end
    local out = {}
    for i = 1, 8 do
        local g = groups[i]
        if not g or g == "" or #g > 4 or not g:match("^%x+$") then return nil end
        out[i] = tonumber(g, 16)
    end
    return out
end

local function parse_ip(s)
    if not s or s == "" then return nil end
    if s:find(":", 1, true) then
        local g = parse_ipv6(s)
        if g then return { fam = 6, g = g } end
        return nil
    end
    local p = parse_ipv4(s)
    if p then return { fam = 4, n = p[1] } end
    return nil
end

local function parse_cidr(c)
    local ip, len = c:match("^([^/]+)/(%d+)$")
    if not ip then ip = c end
    local p = parse_ip(ip)
    if not p then return nil end
    p.len = len and tonumber(len) or (p.fam == 4 and 32 or 128)
    return p
end

local function in_net(ip, net)
    if ip.fam ~= net.fam then return false end
    if ip.fam == 4 then
        local len = net.len
        if len == 0 then return true end
        local mask = lshift(0xFFFFFFFF, 32 - len)
        return band(ip.n, mask) == band(net.n, mask)
    end
    local bits = net.len
    for i = 1, 8 do
        if bits <= 0 then return true end
        local take = bits >= 16 and 16 or bits
        local mask = band(lshift(0xFFFF, 16 - take), 0xFFFF)
        if band(ip.g[i], mask) ~= band(net.g[i], mask) then return false end
        bits = bits - take
    end
    return true
end

local function compile(list)
    local out = {}
    for _, c in ipairs(list) do
        local n = parse_cidr(c)
        if n then out[#out + 1] = n end
    end
    return out
end
local function load_prefix_file(path)
    local f = io.open(path, "r")
    if not f then return nil end
    local list = {}
    for line in f:lines() do
        local s = line:match("^([^#]*)") or ""
        s = s:match("^%s*(.-)%s*$")
        if s ~= "" then list[#list + 1] = s end
    end
    f:close()
    if #list == 0 then return nil end
    return list
end
local CF_NETS = compile(CF)
local AN_NETS = compile(ANTHROPIC)
local SAIL_NETS = compile(load_prefix_file(DIR .. "sail-ips.txt") or SAIL)

local function in_any(ip, nets)
    if not ip then return false end
    for _, n in ipairs(nets) do
        if in_net(ip, n) then return true end
    end
    return false
end

local function read_file(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local d = f:read("*a")
    f:close()
    return d
end

local function is_robots_text(body)
    if not body or body == "" then return false end
    local head = body:sub(1, 512):lower()
    if head:find("<html", 1, true) or head:find("<!doctype", 1, true) or head:find("{", 1, true) then return false end
    return true
end

local ctx = ngx.ctx
local uri = ngx.var.uri

if uri == "/__honeyenv__" then return end

if uri == "/robots.txt" then
    ctx.claude_robots = true
    local enc = ngx.var.http_accept_encoding
    if enc and enc ~= "" then
        ctx.claude_robots_ae = enc
        ngx.req.clear_header("Accept-Encoding")
    end
    return
end

local ua = ngx.var.http_user_agent
local hit = false
if ua then
    local l = ua:lower()
    for _, tok in ipairs(UA_TOKENS) do
        if l:find(tok, 1, true) then hit = true; break end
    end
end

if not hit then
    local peer = parse_ip(ngx.var.realip_remote_addr or ngx.var.remote_addr)
    local client = nil
    if peer and in_any(peer, CF_NETS) then
        local h = ngx.var.http_cf_connecting_ip
        if h and h ~= "" then client = parse_ip(h) end
    end
    if not client then client = parse_ip(ngx.var.remote_addr) end
    if client and in_any(client, AN_NETS) then hit = true end
    -- also check the immediate peer (covers the case where remote_addr was rewritten)
    if not hit and peer and in_any(peer, AN_NETS) then hit = true end
    -- Claude-Agent sail addresses follow the same switch as the User-Agent.
    if not hit and BLOCK_CLAUDE_AGENT then
        if client and in_any(client, SAIL_NETS) then hit = true end
        if not hit and peer and in_any(peer, SAIL_NETS) then hit = true end
    end
end

-- When Claude-Agent is allowed, let it through even if its address is in the
-- Anthropic address list, unless the User-Agent also names another blocked agent.
if hit and not BLOCK_CLAUDE_AGENT and ua then
    local l = ua:lower()
    if l:find("claude-agent", 1, true) then
        local other = false
        for _, tok in ipairs(BASE_UA_TOKENS) do
            if l:find(tok, 1, true) then other = true; break end
        end
        if not other then hit = false end
    end
end

if hit then
    local page = read_file(DIR .. "block.html") or "Your access has been revoked\n"
    ngx.status = 403
    ngx.header["Content-Type"] = "text/html; charset=utf-8"
    ngx.header["Cache-Control"] = "no-store"
    ngx.print(page)
    return ngx.exit(403)
end
