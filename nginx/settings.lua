-- claude-block settings.
--
-- block_claude_agent:
--   true  (default): block requests whose User-Agent contains Claude-Agent,
--                    and add the Claude-Agent rule to /robots.txt.
--   false: do not block Claude-Agent, and do not add its rule to /robots.txt.
--          The other Claude user agents and the Anthropic address list are
--          still blocked.
--
-- After changing this file, reload nginx: sudo nginx -s reload
return {
    block_claude_agent = true,
}
