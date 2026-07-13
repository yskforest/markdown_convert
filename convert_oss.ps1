param (
    [Parameter(Mandatory = $true)]
    [string]$SummaryPath,

    [Parameter(Mandatory = $true)]
    [string]$IssuesPath,

    [Parameter(Mandatory = $false)]
    [string]$Title = "HTML Report",

    [Parameter(Mandatory = $false)]
    [string]$OutputPath = "report_oss.html"
)

$ErrorActionPreference = "Stop"

function Get-AbsolutePath {
    param([string]$path)
    if ([System.IO.Path]::IsPathRooted($path)) {
        return $path
    }
    return [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($PSScriptRoot, $path))
}

# Helper function to get HTML entities for non-ASCII characters to prevent Shift-JIS garbling
function ConvertTo-HtmlEntities {
    param([string]$inputString)
    if ([string]::IsNullOrEmpty($inputString)) { return "" }
    $chars = $inputString.ToCharArray()
    $entities = @()
    foreach ($c in $chars) {
        $val = [int]$c
        if ($val -gt 127) {
            $entities += "&#$val;"
        } else {
            $entities += $c
        }
    }
    return $entities -join ""
}

$absoluteSummaryPath = Get-AbsolutePath $SummaryPath
$absoluteIssuesPath = Get-AbsolutePath $IssuesPath
$absoluteOutputPath = Get-AbsolutePath $OutputPath
$safeTitle = ConvertTo-HtmlEntities $Title

if (-not (Test-Path $absoluteSummaryPath)) {
    Write-Error "Summary file not found: $absoluteSummaryPath"
}
if (-not (Test-Path $absoluteIssuesPath)) {
    Write-Error "Issues file not found: $absoluteIssuesPath"
}

Write-Host "Reading markdown files..." -ForegroundColor Cyan
$summaryContent = Get-Content -Path $absoluteSummaryPath -Raw -Encoding utf8
$issuesContent = Get-Content -Path $absoluteIssuesPath -Raw -Encoding utf8

# Encode markdown as Base64 to bypass character encoding corruption and quotes escaping issues in JavaScript template literals
$summaryBase64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($summaryContent))
$issuesBase64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($issuesContent))

$reportDate = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

# HTML Template utilizing OSS CDN libraries (marked.js, highlight.js, lucide icons)
# Set default theme to dark data-theme="dark".
# Uses HTML entities for static text to prevent CP932/Shift-JIS garbling.
# All comments inside JS/CSS are in ASCII to avoid comment parsing line breaks issue.
$htmlTemplate = @'
<!DOCTYPE html>
<html lang="ja" data-theme="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>__TITLE__</title>
    <!-- Google Fonts -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Outfit:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
    
    <!-- Marked.js (Markdown parser) -->
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
    
    <!-- Highlight.js (Code Syntax Highlighting) -->
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/highlight.js@11.8.0/styles/github-dark.min.css">
    <script src="https://cdn.jsdelivr.net/npm/highlight.js@11.8.0/highlight.min.js"></script>
    
    <!-- Lucide Icons -->
    <script src="https://unpkg.com/lucide@latest"></script>

    <style>
        :root {
            --bg-body: #f8fafc;
            --bg-card: #ffffff;
            --text-main: #0f172a;
            --text-muted: #475569;
            --border-color: #e2e8f0;
            --accent-color: #3b82f6;
            --accent-hover: #2563eb;
            --success-color: #22c55e;
            --warning-color: #f59e0b;
            --danger-color: #ef4444;
            --code-bg: #1e293b;
            --sidebar-width: 260px;
            --transition-speed: 0.3s;
        }

        [data-theme="dark"] {
            --bg-body: #0b0f19;
            --bg-card: #151d30;
            --text-main: #f1f5f9;
            --text-muted: #94a3b8;
            --border-color: #1e293b;
            --accent-color: #60a5fa;
            --accent-hover: #3b82f6;
            --code-bg: #0f172a;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            transition: background-color var(--transition-speed), border-color var(--transition-speed);
        }

        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background-color: var(--bg-body);
            color: var(--text-main);
            line-height: 1.6;
            display: flex;
            min-height: 100vh;
        }

        /* Sidebar Layout */
        aside {
            width: var(--sidebar-width);
            background-color: var(--bg-card);
            border-right: 1px solid var(--border-color);
            position: fixed;
            top: 0;
            bottom: 0;
            left: 0;
            display: flex;
            flex-direction: column;
            padding: 2rem 1.5rem;
            z-index: 100;
        }

        .logo-area {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            margin-bottom: 2.5rem;
        }

        .logo-area h2 {
            font-family: 'Outfit', sans-serif;
            font-size: 1.25rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            background: linear-gradient(135deg, var(--accent-color), #8b5cf6);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            white-space: normal;
            word-break: break-word;
        }

        nav {
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
            flex-grow: 1;
        }

        .nav-item {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            padding: 0.75rem 1rem;
            border-radius: 0.5rem;
            text-decoration: none;
            color: var(--text-muted);
            font-size: 0.95rem;
            font-weight: 500;
            cursor: pointer;
        }

        .nav-item:hover, .nav-item.active {
            background-color: rgba(59, 130, 246, 0.1);
            color: var(--accent-color);
        }

        .sidebar-footer {
            margin-top: auto;
            display: flex;
            flex-direction: column;
            gap: 1rem;
        }

        /* Main Content Layout */
        main {
            margin-left: var(--sidebar-width);
            flex-grow: 1;
            padding: 1.5rem 2rem;
            max-width: 1200px;
        }

        header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 1.5rem;
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 1rem;
        }

        .header-title h1 {
            font-family: 'Outfit', sans-serif;
            font-size: 2rem;
            font-weight: 700;
            margin-bottom: 0.5rem;
            letter-spacing: -0.03em;
        }

        .meta-info {
            display: flex;
            align-items: center;
            gap: 1.5rem;
            color: var(--text-muted);
            font-size: 0.875rem;
        }

        .meta-info span {
            display: flex;
            align-items: center;
            gap: 0.35rem;
        }

        /* Controls */
        .controls {
            display: flex;
            gap: 0.75rem;
            align-items: center;
        }

        .theme-toggle-btn {
            background-color: var(--bg-card);
            border: 1px solid var(--border-color);
            color: var(--text-main);
            padding: 0.6rem;
            border-radius: 0.5rem;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 1px 3px rgba(0,0,0,0.05);
        }

        .theme-toggle-btn:hover {
            border-color: var(--accent-color);
            color: var(--accent-color);
        }

        /* Report Cards */
        .report-section {
            background-color: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 1rem;
            padding: 1.5rem 2rem;
            margin-bottom: 1.5rem;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -1px rgba(0, 0, 0, 0.03);
            scroll-margin-top: 1.5rem;
        }

        /* Markdown Styling inside Containers */
        .markdown-body h1, 
        .markdown-body h2, 
        .markdown-body h3 {
            font-family: 'Outfit', sans-serif;
            margin-top: 1rem;
            margin-bottom: 0.75rem;
            font-weight: 600;
            color: var(--text-main);
        }

        .markdown-body h1 {
            font-size: 1.75rem;
            border-bottom: 2px solid var(--border-color);
            padding-bottom: 0.5rem;
        }

        .markdown-body h2 {
            font-size: 1.4rem;
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 0.3rem;
        }

        .markdown-body h3 {
            font-size: 1.15rem;
        }

        .markdown-body p {
            margin-bottom: 1.25rem;
            color: var(--text-muted);
        }

        .markdown-body ul, 
        .markdown-body ol {
            margin-bottom: 1.25rem;
            padding-left: 1.5rem;
            color: var(--text-muted);
        }

        .markdown-body li {
            margin-bottom: 0.4rem;
        }

        .markdown-body blockquote {
            border-left: 4px solid var(--accent-color);
            padding: 0.75rem 1.25rem;
            background-color: rgba(59, 130, 246, 0.05);
            border-radius: 0.25rem;
            margin-bottom: 1.25rem;
            color: var(--text-muted);
        }

        /* Code and Pre */
        .markdown-body pre {
            background-color: var(--code-bg);
            padding: 1.25rem;
            border-radius: 0.75rem;
            overflow-x: auto;
            margin-bottom: 1.25rem;
            border: 1px solid rgba(255, 255, 255, 0.05);
        }

        .markdown-body code {
            font-family: 'JetBrains Mono', 'Fira Code', monospace;
            font-size: 0.9em;
            background-color: rgba(59, 130, 246, 0.08);
            color: var(--accent-color);
            padding: 0.2rem 0.4rem;
            border-radius: 0.25rem;
        }

        .markdown-body pre code {
            background-color: transparent;
            color: inherit;
            padding: 0;
            border-radius: 0;
            font-size: 0.9rem;
        }

        /* Tables */
        .markdown-body table {
            width: 100%;
            border-collapse: collapse;
            margin-bottom: 1.25rem;
            font-size: 0.95rem;
        }

        .markdown-body th, 
        .markdown-body td {
            border: 1px solid var(--border-color);
            padding: 0.75rem 1rem;
            text-align: left;
        }

        .markdown-body th {
            background-color: rgba(59, 130, 246, 0.05);
            font-weight: 600;
        }

        .markdown-body tr:nth-child(even) {
            background-color: rgba(0, 0, 0, 0.01);
        }

        /* Checklists */
        .markdown-body li.task-list-item {
            list-style-type: none;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        /* Custom Status Colors */
        .report-badge {
            display: inline-block;
            padding: 0.2rem 0.6rem;
            font-size: 0.8rem;
            font-weight: 600;
            border-radius: 0.25rem;
        }
        
        .badge-danger {
            background-color: rgba(239, 68, 68, 0.15);
            color: var(--danger-color);
        }

        .badge-warning {
            background-color: rgba(245, 158, 11, 0.15);
            color: var(--warning-color);
        }

        .badge-success {
            background-color: rgba(34, 197, 94, 0.15);
            color: var(--success-color);
        }



        /* Scrollbar Styling */
        ::-webkit-scrollbar {
            width: 8px;
            height: 8px;
        }
        ::-webkit-scrollbar-track {
            background: transparent;
        }
        ::-webkit-scrollbar-thumb {
            background: var(--border-color);
            border-radius: 4px;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: var(--text-muted);
        }

        @media (max-width: 768px) {
            aside {
                display: none;
            }
            main {
                margin-left: 0;
                padding: 1.5rem;
            }
            header {
                flex-direction: column;
                gap: 1rem;
            }
        }
    </style>
</head>
<body>

    <aside>
        <div class="logo-area">
            <svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
            <h2>__TITLE__</h2>
        </div>
        <nav>
            <!-- Uses HTML entity for Japanese to prevent Shift-JIS garbling -->
            <a href="#summary-section" class="nav-item active" onclick="setActiveNav(this)">
                <!-- Inline SVG Info -->
                <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                &#12469;&#12510;&#12522;&#12540;
            </a>
            <!-- Uses HTML entity for Japanese -->
            <a href="#issues-section" class="nav-item" onclick="setActiveNav(this)">
                <!-- Inline SVG Warning -->
                <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>
                &#25351;&#25688;&#20107;&#38917;&#12539;&#25913;&#21892;&#28857;
            </a>
        </nav>
        <div class="sidebar-footer">
            <button class="theme-toggle-btn" onclick="toggleTheme()" title="&#12486;&#12540;&#12510;&#20999;&#12426;&#26367;&#12360;">
                <!-- Show Sun by default (dark theme) -->
                <svg id="theme-icon-sun" xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line></svg>
                <svg id="theme-icon-moon" style="display: none;" xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>
            </button>
        </div>
    </aside>

    <main>
        <header>
            <div class="header-title">
                <h1>__TITLE__</h1>
                <div class="meta-info">
                    <span>
                        <svg style="vertical-align: middle; margin-right: 4px;" xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
                        <!-- Uses HTML entity for Japanese -->
                        &#29983;&#25104;&#26085;&#26178;: __REPORT_DATE__
                    </span>
                </div>
            </div>
        </header>

        <section id="summary-section" class="report-section markdown-body">
            <!-- summary.md contents will load here -->
        </section>

        <section id="issues-section" class="report-section markdown-body">
            <!-- issues.md contents will load here -->
        </section>


    </main>

    <script>
        const summaryBase64 = "__SUMMARY_BASE64__";
        const issuesBase64 = "__ISSUES_BASE64__";

        function decodeB64(base64) {
            const binaryString = atob(base64);
            const bytes = new Uint8Array(binaryString.length);
            for (let i = 0; i < binaryString.length; i++) {
                bytes[i] = binaryString.charCodeAt(i);
            }
            return new TextDecoder().decode(bytes);
        }

        window.addEventListener('DOMContentLoaded', () => {
            const summaryMd = decodeB64(summaryBase64);
            const issuesMd = decodeB64(issuesBase64);

            if (typeof marked !== 'undefined') {
                marked.use({
                    gfm: true,
                    breaks: true
                });
                document.getElementById('summary-section').innerHTML = marked.parse(summaryMd);
                document.getElementById('issues-section').innerHTML = marked.parse(issuesMd);
            } else {
                document.getElementById('summary-section').innerText = summaryMd;
                document.getElementById('issues-section').innerText = issuesMd;
            }

            if (typeof hljs !== 'undefined') {
                hljs.highlightAll();
            }

            parseReportStyles();

            if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
                document.documentElement.setAttribute('data-theme', 'light');
                updateThemeIcons(false);
            } else {
                document.documentElement.setAttribute('data-theme', 'dark');
                updateThemeIcons(true);
            }
        });

        function parseReportStyles() {
            // Unicode escapes to prevent Shift-JIS parser corruption
            const textChangesRequested = "\u5909\u66f4\u8981\u6c42\u3042\u308a";
            const textMustFix = "Must Fix";
            const textShouldFix = "Should Fix";
            const textNiceToHave = "Nice to Have";
            
            const labelHigh = "\u512a\u5148\u5ea6\uff1a\u9ad8"; 
            const labelMid = "\u512a\u5148\u5ea6\uff1a\u4e2d"; 
            const labelLow = "\u512a\u5148\u5ea6\uff1a\u4f4e"; 

            document.querySelectorAll('code').forEach((el) => {
                const text = el.innerText.trim();
                if (text.includes(textChangesRequested) || text.includes(textMustFix) || text.includes(labelHigh)) {
                    el.className = 'report-badge badge-danger';
                } else if (text.includes(textShouldFix) || text.includes(labelMid)) {
                    el.className = 'report-badge badge-warning';
                } else if (text.includes(textNiceToHave) || text.includes(labelLow)) {
                    el.className = 'report-badge badge-success';
                }
            });
        }

        function toggleTheme() {
            const currentTheme = document.documentElement.getAttribute('data-theme');
            const targetTheme = currentTheme === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', targetTheme);
            updateThemeIcons(targetTheme === 'dark');
        }

        function updateThemeIcons(isDark) {
            const sunIcon = document.getElementById('theme-icon-sun');
            const moonIcon = document.getElementById('theme-icon-moon');
            if (isDark) {
                sunIcon.style.display = 'inline';
                moonIcon.style.display = 'none';
            } else {
                sunIcon.style.display = 'none';
                moonIcon.style.display = 'inline';
            }
        }

        function setActiveNav(element) {
            document.querySelectorAll('.nav-item').forEach(item => item.classList.remove('active'));
            element.classList.add('active');
        }

        window.addEventListener('scroll', () => {
            const sections = document.querySelectorAll('.report-section');
            const navItems = document.querySelectorAll('.nav-item');
            
            let currentSectionId = '';
            sections.forEach(section => {
                const sectionTop = section.offsetTop;
                if (window.pageYOffset >= sectionTop - 100) {
                    currentSectionId = section.getAttribute('id');
                }
            });

            if (currentSectionId) {
                navItems.forEach(item => {
                    item.classList.remove('active');
                    if (item.getAttribute('href') === '#' + currentSectionId) {
                        item.classList.add('active');
                    }
                });
            }
        });
    </script>
</body>
</html>
'@

# HTML content replacements utilizing split/join pattern to bypass .NET method resolution bug
$htmlContent = ($htmlTemplate -split "__TITLE__") -join $safeTitle
$htmlContent = ($htmlContent -split "__SUMMARY_BASE64__") -join $summaryBase64
$htmlContent = ($htmlContent -split "__ISSUES_BASE64__") -join $issuesBase64
$htmlContent = ($htmlContent -split "__REPORT_DATE__") -join $reportDate

Write-Host "Generating HTML output..." -ForegroundColor Cyan
$htmlContent | Out-File -FilePath $absoluteOutputPath -Encoding utf8

Write-Host "Successfully generated report (OSS): $absoluteOutputPath" -ForegroundColor Green
