-- claude-block: robots.txt body filter (append Claude rules, keep existing rules)
local DIR = "/etc/nginx/claude-block/"
local ctx = ngx.ctx
if not ctx.claude_robots or ctx.claude_robots_skip then return end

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

local ROBOTS_ADD = "User-agent: ClaudeBot\nDisallow: /\n\nUser-agent: Claude-Web\nDisallow: /\n\nUser-agent: Claude-User\nDisallow: /\n\nUser-agent: Claude-SearchBot\nDisallow: /\n\nUser-agent: anthropic-ai\nDisallow: /\n"
if BLOCK_CLAUDE_AGENT then
    ROBOTS_ADD = ROBOTS_ADD .. "\nUser-agent: Claude-Agent\nDisallow: /\n"
end
local chunk = ngx.arg[1] or ""
local eof = ngx.arg[2]
ctx.claude_robots_buf = (ctx.claude_robots_buf or "") .. chunk
if not eof then
    ngx.arg[1] = nil
    return
end
local b = ctx.claude_robots_buf
local orig = ctx.claude_robots_orig_status or 0
local keep = false
if orig == 200 and b ~= "" then
    local head = b:sub(1, 1024):lower()
    if not (head:find("<html", 1, true) or head:find("<!doctype", 1, true) or b:match("^%s*{")) then
        keep = true
    end
end
local out
if keep then
    if b:find("User-agent: ClaudeBot", 1, true) then
        -- Earlier deployments already added the first five rules.
        -- Add Claude-Agent when that older set is present without it.
        if BLOCK_CLAUDE_AGENT and not b:find("User-agent: Claude-Agent", 1, true) then
            if b:sub(-1) ~= "\n" then b = b .. "\n" end
            out = b .. "\nUser-agent: Claude-Agent\nDisallow: /\n"
        else
            out = b
        end
    else
        if b:sub(-1) ~= "\n" then b = b .. "\n" end
        out = b .. "\n" .. ROBOTS_ADD
    end
else
    out = ROBOTS_ADD
end
ngx.arg[1] = out
