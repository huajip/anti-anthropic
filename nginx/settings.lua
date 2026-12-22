-- claude-block settings.
--
-- block_claude_agent:
--   true  (default): block requests whose User-Agent contains Claude-Agent,
--                    block the Claude-Agent addresses from data/sail-ips.txt,
--                    and add the Claude-Agent rule to /robots.txt.
--   false: do not block Claude-Agent, do not block those sail addresses, and
--          do not add its rule to /robots.txt. The other Claude user agents
--          and the static Anthropic address list in data/ips.txt stay blocked.
--
-- After changing this file, reload nginx: sudo nginx -s reload
return {
    block_claude_agent = true,
}
