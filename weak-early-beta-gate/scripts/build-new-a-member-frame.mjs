import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';

const memberStyles = `
body[data-cloud-mode=member] .member-purchase{display:inline-flex;align-items:center;min-height:44px;padding:8px 14px;border:1px solid var(--blue);border-radius:9px;color:var(--blue);font-weight:700;text-decoration:none}
body[data-cloud-mode=member] .member-purchase:hover{background:color-mix(in srgb,var(--blue) 12%,var(--panel-solid))}
.member-locked-row{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px;padding:8px 12px;border:1px solid var(--line);border-radius:12px;background:var(--panel-solid)}
.member-locked-message{color:var(--muted);font-weight:650;word-break:keep-all;overflow-wrap:anywhere}
.member-locked-row .member-purchase{margin-inline-start:auto;justify-content:center;text-align:center;max-width:100%;overflow-wrap:anywhere}
.member-locked-row .member-purchase:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
@media(max-width:520px){.member-locked-row .member-purchase{width:100%}}
#member-invite:not([hidden]){display:flex;align-items:center;flex-wrap:wrap;gap:6px 16px;padding:12px 16px 4px;margin:0 0 16px;border:1px solid var(--line);border-radius:14px;background:var(--panel-solid);line-height:1.55;overflow-wrap:anywhere}
#member-invite strong{display:block;color:var(--blue);font-size:calc(15px * var(--text-scale))}
#member-invite span{display:block;font-size:calc(13px * var(--text-scale));margin-top:3px;color:var(--muted)}
#member-invite strong,#member-invite span{word-break:keep-all;line-break:strict;text-wrap:balance}
#member-invite .member-scope{flex:1 1 460px}
#member-invite .member-purchase{justify-content:center;font-size:calc(14px * var(--text-scale));max-width:100%}
#member-invite .member-links{display:flex;flex:1 1 100%;align-items:baseline;flex-wrap:wrap;gap:0 16px;font-size:calc(13px * var(--text-scale));color:var(--muted)}
#member-invite .member-links a,#member-invite summary{display:inline-block;min-height:44px;padding:11px 0;color:var(--blue);text-decoration:underline;text-underline-offset:3px;cursor:pointer}
#member-invite summary{display:list-item;list-style:revert;color:var(--muted);text-decoration:none}
#member-invite details[open]{flex-basis:100%}
#member-invite ol{margin:0 0 10px;padding-left:1.6em;line-height:1.8;word-break:auto-phrase}
#member-invite li+li{margin-top:4px}
#member-invite a:focus-visible,#member-invite summary:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
@media(max-width:720px){#member-invite .member-purchase{width:100%;margin-top:4px}#member-invite .member-links{justify-content:space-between;column-gap:10px}}
body[data-cloud-mode=member] form label{display:block;margin:14px 0}
body[data-cloud-mode=member] form select,body[data-cloud-mode=member] form input{max-width:100%;min-height:44px}
`;

export async function buildNewAMemberFrame(gate, html, settingsModal, settingsTrigger, helpModal) {
  const ownerGuard = '<script src="/auth/guard.js" defer></script>';
  const ownerLoader = '<script src="/new-a-assets/owner-loader.js" defer></script>';
  const memberScripts = ['member-presentation', 'member-loader']
    .map(name => '<script src="/new-a-assets/' + name + '.js" defer fetchpriority="high"></script>')
    .join('');
  assert(html.includes(ownerGuard) && html.includes(ownerLoader), 'Owner shell scripts changed');
  const appHead = [
    '<link rel="manifest" href="/cloud-app/app.webmanifest">',
    '<link rel="apple-touch-icon" sizes="180x180" href="/cloud-app/cloud-180.png">',
    '<link rel="icon" type="image/png" sizes="192x192" href="/cloud-app/cloud-192.png">',
    '<meta name="apple-mobile-web-app-title" content="天底極致">',
    '<meta name="theme-color" content="#0c1424">',
  ].join('');
  const shell = html
    .replace('</title>', '</title>' + appHead)
    .replace(ownerGuard, '')
    .replace(ownerLoader, '{{MEMBER_PAGE_SCRIPTS}}' + memberScripts)
    .replace('<body data-page=', '<body data-cloud-mode="member" data-page=')
    .replace('</style>', memberStyles + '</style>');
  const generated = [
    '// Build-only data-free member shell. Do not commit generated files.',
    'const SHELL=' + JSON.stringify(shell) + ';',
    'const SETTINGS_DIALOG=' + JSON.stringify(settingsModal) + ';',
    'const HELP_DIALOG=' + JSON.stringify(helpModal) + ';',
    'const SETTINGS_TRIGGER=' + JSON.stringify(settingsTrigger) + ';',
    'export function memberFrame(path: string, _tier: "premium" | "free" = "premium"): string {',
    '  const page = path === "/weak_early_beta_analytics.html" ? "analytics" : path === "/weak_early_beta_settings.html" ? "settings" : "home";',
    '  const title = page === "analytics" ? "アナリティクス" : page === "settings" ? "設定" : "ダッシュボード";',
    '  const content = \'<aside id="member-invite" hidden></aside><p id="member-state" role="status">読込中</p><button id="member-retry" hidden>再試行</button><div id="member-content"></div>\';',
    '  const view = page === "settings" ? \'<section class="panel cloud-settings" aria-labelledby="cloud-settings-title"><h1 id="cloud-settings-title">設定</h1>\' + content + \'</section>\' : content;',
    '  const pageScript = page === "settings" ? \'<script src="/new-a-assets/member-settings.js" defer fetchpriority="high"></script>\' : page === "analytics" ? \'<script src="/new-a-assets/reference-analytics.js" defer fetchpriority="high"></script>\' : "";',
    '  const selected = "./weak_early_beta_" + (page === "home" ? "latest" : page) + ".html";',
    '  return SHELL.replaceAll("{{INITIAL_THEME}}", "dark").replace("{{INITIAL_THEME_SCRIPT}}", "").replaceAll("{{TITLE}}", title).replaceAll("{{PAGE}}", page).replace("{{MEMBER_PAGE_SCRIPTS}}", pageScript).replace("{{HELP_DIALOG}}", HELP_DIALOG).replace("{{SETTINGS_DIALOG}}", page !== "settings" ? SETTINGS_DIALOG : "").replace("{{SETTINGS_TRIGGER}}", page !== "settings" ? SETTINGS_TRIGGER : "").replace("{{VIEW}}", view).replace(\'class="nav-link" href="\' + selected + \'"\', \'class="nav-link active" aria-current="page" href="\' + selected + \'"\');',
    '}',
    '',
  ].join('\n');
  await fs.mkdir(path.join(gate, 'src'), { recursive: true });
  await fs.writeFile(path.join(gate, 'src/new-a-member-frame.generated.ts'), generated);
}
