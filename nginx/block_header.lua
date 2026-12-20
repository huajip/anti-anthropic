-- claude-block: robots.txt header filter
local ctx = ngx.ctx
if not ctx.claude_robots then return end
local s = ngx.status
if s == 301 or s == 302 or s == 303 or s == 307 or s == 308 then
    ctx.claude_robots_skip = true
    return
end
ctx.claude_robots_orig_status = s
ngx.status = 200
ngx.header["Content-Type"] = "text/plain; charset=utf-8"
ngx.header["Content-Length"] = nil
ngx.header["Content-Encoding"] = nil
ngx.header["Last-Modified"] = nil
ngx.header["ETag"] = nil
ngx.header["Accept-Ranges"] = nil
