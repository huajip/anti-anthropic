# Anti Anthropic

Return HTTP 403 and a notice page to Claude and Anthropic crawlers, in the style of Anthropic's own account suspension emails.

Matched requests receive [page/block.html](page/block.html):

![Block page](page/preview.png)

The page matches requests whose `User-Agent` contains any of these names:

- `ClaudeBot`
- `Claude-Web`
- `Claude-User`
- `Claude-SearchBot`
- `anthropic-ai`

It also matches requests from the Anthropic addresses in [data/ips.txt](data/ips.txt).

## Why This Exists

On December 18, 2026, Anthropic announced ([*Expanding our safeguards on AI research*](https://www.anthropic.com/news/expanding-safeguards-ai-research)) that, starting with its next Opus model, it will block research on LLM pretraining, including pretraining data, tokenizers, model architectures, optimizers, and scaling, at all model sizes. It will also limit how much each new publicly released model improves at LLM research and development, while its internal research models do not have these limits.

The Anthropic address list comes from [LEXUGE/robotic](https://github.com/LEXUGE/robotic), which also provides nftables and Cloudflare rules for dropping those addresses. Dropping a connection does not return a page, so this repository responds at the web server instead.

## robots.txt

Add the rules in [robots.txt](robots.txt) to your site's `robots.txt`:

```
User-agent: ClaudeBot
Disallow: /

User-agent: Claude-Web
Disallow: /

User-agent: Claude-User
Disallow: /

User-agent: Claude-SearchBot
Disallow: /

User-agent: anthropic-ai
Disallow: /
```

`robots.txt` only asks crawlers to comply. The nginx configuration below enforces the block.

## nginx with Lua

This option needs nginx with the lua-nginx-module. OpenResty includes it.

1. Copy the files:

   ```sh
   sudo mkdir -p /etc/nginx/claude-block
   sudo cp page/block.html nginx/block_rewrite.lua nginx/block_header.lua nginx/block_body.lua /etc/nginx/claude-block/
   sudo cp nginx/claude-block.conf /etc/nginx/conf.d/claude-block.conf
   ```

2. Make sure `/etc/nginx/conf.d/*.conf` is included inside the `http {}` block. If your nginx includes that directory elsewhere, include [nginx/claude-block.conf](nginx/claude-block.conf) inside `http {}` or inside each `server {}` block instead.

3. Check the configuration and reload:

   ```sh
   sudo nginx -t
   sudo nginx -s reload
   ```

With this option, `/robots.txt` stays readable and gets the five Claude rules appended if they are not already present.

If the files are installed in another directory, change `DIR` at the top of `block_rewrite.lua` and the paths in `claude-block.conf`.

## nginx without Lua

[nginx/plain-nginx.conf](nginx/plain-nginx.conf) uses nginx's built-in `map` and `geo` directives and `error_page 403`. Follow the comments in that file. Add the rules from [robots.txt](robots.txt) to your own `robots.txt`, and keep `/robots.txt` readable by the crawlers.

## Behind Cloudflare

When a site is proxied by Cloudflare, the origin server sees a Cloudflare address instead of the visitor's address. The Lua option reads `CF-Connecting-IP` only when the connection comes from a Cloudflare address range. For the plain nginx option, configure the realip module with Cloudflare's IP ranges and `real_ip_header CF-Connecting-IP;`.

A Cloudflare WAF rule with the action **Block** shows Cloudflare's own block page, not this page.

## Test

```sh
curl -i -A 'ClaudeBot' https://example.com/
curl -i -A 'Mozilla/5.0' https://example.com/
curl -i https://example.com/robots.txt
```

The first request should return `403` and the block page. The second should return the normal page. The third should include the Claude rules.

## Uninstall

Remove the include or the copied configuration, then run:

```sh
sudo nginx -t
sudo nginx -s reload
```
