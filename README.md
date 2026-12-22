# Anti Anthropic

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

Return HTTP 403 and a notice page to Claude and Anthropic crawlers, in the style of Anthropic's own account suspension emails.

Matched requests receive [page/block.html](page/block.html):

![Block page](page/preview.png)

The page matches requests whose `User-Agent` contains any of these names:

- `ClaudeBot`
- `Claude-Web`
- `Claude-User`
- `Claude-SearchBot`
- `anthropic-ai`
- `Claude-Agent` (can be allowed with the [Claude-Agent switch](#claude-agent-switch))

It also matches requests from the Anthropic crawler addresses in [data/ips.txt](data/ips.txt), and, when `Claude-Agent` is blocked, from the hosted-browser addresses in [data/sail-ips.txt](data/sail-ips.txt).

## Why This Exists

From https://github.com/LEXUGE/robotic#why-this-exists
> From https://github.com/the-shop/mitnc/tree/main#why-this-exists
> > On December 18, 2026, Anthropic announced ([*Expanding our safeguards on AI research*](https://www.anthropic.com/news/expanding-safeguards-ai-research)) that starting with its next Opus model it will block public users from conducting LLM pretraining research (pretraining data, tokenizers, model architectures, optimizers, and scaling, at all model sizes) and cap released models' AI R&D capabilities — while keeping its own internal research models uncapped.
> >
> > Public builders should not have to donate code, research, benchmarks, or prose to a lab that restricts public AI R&D while keeping its own internal research models unrestricted.

The Anthropic crawler address list in [data/ips.txt](data/ips.txt) comes from [LEXUGE/robotic](https://github.com/LEXUGE/robotic), which also provides nftables and Cloudflare rules for dropping those addresses. Those prefixes are kept as a static list. Anthropic's hosted browser (`Claude-Agent`) publishes a separate, frequently rotated list at [https://claude.com/.well-known/sail](https://claude.com/.well-known/sail). That list is stored in [data/sail-ips.txt](data/sail-ips.txt) and refreshed by [scripts/update-sail-ips.py](scripts/update-sail-ips.py). The `robots.txt` rules come from [the-shop/mitnc](https://github.com/the-shop/mitnc#4-block-anthropic-crawlers-on-self-hosted-sitesdocs-optional). Dropping a connection does not return a page, so this repository responds at the web server instead.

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

User-agent: Claude-Agent
Disallow: /
```

`robots.txt` only asks crawlers to comply. The nginx configuration below enforces the block.

## nginx with Lua

This option needs nginx with the lua-nginx-module. OpenResty includes it.

1. Copy the files:

   ```sh
   sudo mkdir -p /etc/nginx/claude-block
   sudo cp page/block.html nginx/block_rewrite.lua nginx/block_header.lua nginx/block_body.lua nginx/settings.lua data/sail-ips.txt /etc/nginx/claude-block/
   sudo cp nginx/claude-block.conf /etc/nginx/conf.d/claude-block.conf
   ```

2. Make sure `/etc/nginx/conf.d/*.conf` is included inside the `http {}` block. If your nginx includes that directory elsewhere, include [nginx/claude-block.conf](nginx/claude-block.conf) inside `http {}` or inside each `server {}` block instead.

3. Check the configuration and reload:

   ```sh
   sudo nginx -t
   sudo nginx -s reload
   ```

With this option, `/robots.txt` stays readable and gets the six Claude rules appended if they are not already present.

If the files are installed in another directory, change `DIR` at the top of `block_rewrite.lua` and `block_body.lua`, and the paths in `claude-block.conf`.

## nginx without Lua

[nginx/plain-nginx.conf](nginx/plain-nginx.conf) uses nginx's built-in `map` and `geo` directives and `error_page 403`. Follow the comments in that file. Add the rules from [robots.txt](robots.txt) to your own `robots.txt`, and keep `/robots.txt` readable by the crawlers.

## Claude-Agent switch

`Claude-Agent` is the User-Agent that Anthropic's hosted browser uses when it opens a site for a user. Those browsers also come from the addresses published at [https://claude.com/.well-known/sail](https://claude.com/.well-known/sail) under the `Claude-Agent` service. Both the User-Agent and the sail addresses are blocked by default. You can choose not to block them when you deploy. The other Claude user agents and the static crawler addresses in [data/ips.txt](data/ips.txt) stay blocked either way.

For nginx with Lua, edit [nginx/settings.lua](nginx/settings.lua):

```lua
return {
    block_claude_agent = true,
}
```

Set `block_claude_agent` to `false` to allow `Claude-Agent`. When it is `false`, requests with `Claude-Agent` in the User-Agent are allowed even if they come from an address in the Anthropic address list, requests from the sail addresses are not blocked by address alone, and `/robots.txt` does not get the `Claude-Agent` rule. If `settings.lua` is missing, `Claude-Agent` is blocked. Reload nginx after changing the file.

For nginx without Lua, edit the Claude-Agent switch in [nginx/plain-nginx.conf](nginx/plain-nginx.conf):

```nginx
map $host $block_claude_agent {
    default 1;
}
```

Change `default 1;` to `default 0;` to allow `Claude-Agent`.

If you allow `Claude-Agent` and you copy [robots.txt](robots.txt) into your site's `robots.txt` by hand, leave out these two lines:

```
User-agent: Claude-Agent
Disallow: /
```

## Address lists

[data/ips.txt](data/ips.txt) is the static crawler list. It is copied from [LEXUGE/robotic](https://github.com/LEXUGE/robotic) and is also written into the Lua and plain nginx configurations. Update it by hand when that upstream list changes.

[data/sail-ips.txt](data/sail-ips.txt) is the `Claude-Agent` list from `https://claude.com/.well-known/sail`. The same prefixes are written into [nginx/block_rewrite.lua](nginx/block_rewrite.lua) and [nginx/plain-nginx.conf](nginx/plain-nginx.conf). The sail document also names crawler prefixes; those stay out of `sail-ips.txt`, because crawler blocking is independent of the Claude-Agent switch.

## Auto-update

[scripts/update-sail-ips.py](scripts/update-sail-ips.py) fetches the sail document, keeps the `Claude-Agent` prefixes, and writes `data/sail-ips.txt` plus the matching nginx snippets. It needs Python 3 and the standard library only.

```sh
python3 scripts/update-sail-ips.py
```

The last line of output is `changed` or `unchanged`. The script exits `0` on success and non-zero on failure. If the fetch fails, times out, returns an invalid document, or yields an empty `Claude-Agent` list, the existing files are left unchanged.

On a server, run it from a checkout of this repository, copy the updated files into place, and reload nginx only when the script prints `changed`:

```sh
python3 scripts/update-sail-ips.py --reload-nginx
```

`--reload-nginx` runs `nginx -t` and `nginx -s reload` after a successful change. `--on-change 'command'` runs a command instead, for example to copy files into `/etc/nginx/claude-block/` before the reload. For nginx with Lua, copy `data/sail-ips.txt` to `/etc/nginx/claude-block/sail-ips.txt`. For nginx without Lua, copy the regenerated [nginx/plain-nginx.conf](nginx/plain-nginx.conf).

A cron entry that checks every six hours:

```
17 */6 * * * cd /path/to/anti-anthropic && python3 scripts/update-sail-ips.py --on-change 'sudo cp data/sail-ips.txt /etc/nginx/claude-block/sail-ips.txt && sudo nginx -t && sudo nginx -s reload'
```

A systemd timer can run the same command. The GitHub Actions workflow [update-sail-ips.yml](.github/workflows/update-sail-ips.yml) runs the script on that schedule and on demand, and commits only when the list changed.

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

## License

This repository is licensed under [MITNC-1.0](LICENSE).
