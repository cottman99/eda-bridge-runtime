from __future__ import annotations

from eda_bridge_runtime.html_utils import html_to_markdown


def test_html_to_markdown_extracts_main_and_strips_chrome() -> None:
    raw = """<!doctype html>
    <html>
      <head>
        <title>open_design — ADS Python Documentation</title>
        <style>.x { color: red; }</style>
      </head>
      <body>
        <nav>Sidebar Navigation</nav>
        <main id="ks-content">
          <h1>open_design <a class="headerlink" href="#open-design">#</a></h1>
          <p>Opens a design with <code>de.open_design()</code>.</p>
          <pre>design = de.open_design("lib:cell:schematic")</pre>
          <ul>
            <li>Supports <a href="https://example.com/api">API Docs</a></li>
            <li>Ignores <a href="#local">internal anchor</a></li>
          </ul>
        </main>
        <footer>Copyright Footer</footer>
        <script>console.log("ignore")</script>
      </body>
    </html>
    """
    html_title, first_h1, md = html_to_markdown(raw, skip_internal_links=True)
    assert html_title == "open_design — ADS Python Documentation"
    assert first_h1 == "open_design"
    assert "Sidebar Navigation" not in md
    assert "Copyright Footer" not in md
    assert "console.log" not in md
    assert "`de.open_design()`" in md
    assert 'design = de.open_design("lib:cell:schematic")' in md
    assert "[API Docs](https://example.com/api)" in md
    assert "(#local)" not in md
    assert "internal anchor" in md
