# Frameworks and import
import httpx
import asyncio
import json
from pathlib import Path
import psutil
import sys
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    Header, Button, RichLog, Static, Input, Label,
        TabbedContent, TabPane, DataTable
)

# Server Settings
JAR_NAME = "server.jar"
RAM_MIN = "2G"
RAM_MAX = "4G"
BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
MODRINTH_API = "https://" + "api." + "modrinth.com" + "/v2"

def save_server_dir(path: Path) -> None:
    CONFIG_FILE.write_text(
        json.dumps({"server_dir": str(path)}, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )


def find_server_dir() -> Path | None:
    if CONFIG_FILE.exists():
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        saved_path = Path(data.get("server_dir", ""))
        if (saved_path / JAR_NAME).exists():
            return saved_path

    for candidate in [BASE_DIR, BASE_DIR / "server"]:
        if (candidate / JAR_NAME).exists():
            save_server_dir(candidate)
            return candidate

    home = Path.home()
    for root, dirs, files in home.walk():
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "venv"]
        if JAR_NAME in files:
            save_server_dir(root)
            return root
    return None


class EulaModal(ModalScreen[bool]):
    """Window for accepting EULA"""

    CSS = """
    EulaModal {
        align: center middle;
    }
    #eula_dialog {
        width: 54;
        height: 11;
        border: thick cyan;
        background: $surface;
        padding: 1 2;
    }
    #eula_buttons {
        margin-top: 1;
        align: center middle;
    }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="eula_dialog"):
            yield Label("Do you accept Minecraft (Microsoft) EULA\n(https://aka.ms)?")
            with Horizontal(id="eula_buttons"):
                yield Button("Accept", id="eula_yes", variant="success")
                yield Button("Deny", id="eula_no", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "eula_yes")


class MinecraftPanel(App):
    CSS = """
    #buttons {
        height: 3;
        margin-bottom: 1;
    }
    Button {
        margin-right: 1;
    }
    TabbedContent {
        height: 1fr;
    }
    #main_area {
        height: 1fr;
    }
    #console {
        width: 3fr;
        border: solid green;
    }
    #stats {
        width: 1fr;
        border: solid cyan;
        padding: 1;
    }
    #cmd_input {
        margin-top: 1;
    }
    #plugins_table {
        height: 1fr;
        margin-top: 1;
    }
    #download_table {
        height: 1fr;
        margin-top: 1;
    }
    #search_bar {
     height: 3;
    }
    #plugin_search_input {
     width: 1fr;
     margin-right: 1;
    }
    """

    def __init__(self):
        super().__init__()
        self.process = None
        self.server_dir = find_server_dir()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Horizontal(id="buttons"):
            yield Button("Start", id="btn_start", variant="success")
            yield Button("Restart", id="btn_restart", variant="primary")
            yield Button("Stop", id="btn_stop", variant="warning")
            yield Button("Kill", id="btn_kill", variant="error")
            yield Button("Exit", id="btn_exit")

        with TabbedContent():
            with TabPane("Console", id="tab_console"):
                with Horizontal(id="main_area"):
                    yield RichLog(id="console", markup=True)
                    with Vertical(id="stats"):
                        yield Static("Status: Offline\nRAM: 0 MB / 4096 MB\nCPU: 0%", id="status_text")
                yield Input(placeholder="Enter server command (e.g. op, say, stop)...", id="cmd_input")

            with TabPane("Plugins", id="tab_plugins"):
                yield Button("Refresh list", id="btn_refresh_plugins", variant="primary")
                yield DataTable(id="plugins_table")

            with TabPane("Download", id="tab_download"):
                with Horizontal(id="search_bar"):
                    yield Input(placeholder="Search plugins on Modrinth (e.g. EssentialsX, Vault)...", id="plugin_search_input")
                    yield Button("Search", id="btn_search_plugin", variant="primary")
                yield DataTable(id="download_table")
                yield Static("Select a plugin row and press Enter to download.", id="download_status")

    def on_mount(self) -> None:
        self.set_interval(1.0, self.update_stats)

        log = self.query_one("#console", RichLog)
        if self.server_dir:
            log.write(f"[bold green]Kernel is found:[/] {self.server_dir / JAR_NAME}")
        else:
            log.write("[bold red]Kernel is not found![/]")

        table = self.query_one("#plugins_table", DataTable)
        table.cursor_type = "row"
        table.add_columns("Plugin File", "Status", "Size (KB)")
        self.refresh_plugins()

        dl_table = self.query_one("#download_table", DataTable)
        dl_table.cursor_type = "row"
        dl_table.add_columns("Name", "Downloads", "Description")

    def update_stats(self) -> None:
        stats_widget = self.query_one("#status_text", Static)
        if self.process and self.process.returncode is None:
            try:
                proc = psutil.Process(self.process.pid)
                ram_mb = proc.memory_info().rss / (1024 * 1024)
                cpu_pct = proc.cpu_percent(interval=None)
                stats_widget.update(
                    f"[bold green]Status: Online[/]\n"
                    f"PID: {self.process.pid}\n"
                    f"RAM: {ram_mb:.1f} MB / 4096 MB\n"
                    f"CPU: {cpu_pct:.1f}%"
                )
            except psutil.NoSuchProcess:
                pass
        else:
            stats_widget.update("[bold red]Status: Offline[/]\nRAM: 0 MB / 4096 MB\nCPU: 0%")

    def refresh_plugins(self) -> None:
        table = self.query_one("#plugins_table", DataTable)
        table.clear()
        if not self.server_dir:
            return

        plugins_dir = self.server_dir / "plugins"
        plugins_dir.mkdir(exist_ok=True)

        for file in sorted(plugins_dir.iterdir()):
            if file.name.endswith(".jar"):
                size_kb = file.stat().st_size / 1024
                table.add_row(file.name, "[bold green]Enabled[/]", f"{size_kb:.1f}", key=file.name)
            elif file.name.endswith(".jar.disabled"):
                size_kb = file.stat().st_size / 1024
                table.add_row(file.name, "[bold red]Disabled[/]", f"{size_kb:.1f}", key=file.name)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if not self.server_dir or not event.row_key.value:
            return
    
        if event.data_table.id == "plugins_table":
            filename = event.row_key.value
            plugins_dir = self.server_dir / "plugins"
            file_path = plugins_dir / filename

            if filename.endswith(".jar"):
                file_path.rename(plugins_dir / f"{filename}.disabled")
            elif filename.endswith(".jar.disabled"):
                new_name = filename.removesuffix(".disabled")
                file_path.rename(plugins_dir / new_name)

            self.refresh_plugins()

        elif event.data_table.id == "download_table":
            self.download_plugin(event.row_key.value)

    @work
    async def search_plugins(self) -> None:
        query = self.query_one("#plugin_search_input", Input).value.strip()
        status = self.query_one("#download_status", Static)
        table = self.query_one("#download_table", DataTable)

        if not query:
            return

        status.update(f"[cyan]Searching '{query}' on Modrinth...[/]")
        table.clear()

        url = f"{MODRINTH_API}/search"
        params = {
            "query": query,
            "facets": '[["project_type:plugin"]]',
            "limit": 15,
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                hits = resp.json().get("hits", [])

            for item in hits:
                table.add_row(
                    item["title"],
                    str(item["downloads"]),
                    item["description"][:50],
                    key=item["project_id"],
                )
            status.update(f"[green]Found {len(hits)} plugins. Click a row to install.[/]")
        except Exception as e:
            status.update(f"[red]Search error: {e}[/]")

    @work
    async def download_plugin(self, project_id: str) -> None:
        status = self.query_one("#download_status", Static)
        if not self.server_dir:
            status.update("[red]Server folder not found![/]")
            return

        status.update("[cyan]Fetching plugin file from Modrinth...[/]")
        url = f"{MODRINTH_API}/project/{project_id}/version"

        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                versions = resp.json()

                if not versions:
                    status.update("[red]No downloadable files found for this plugin.[/]")
                    return

                latest_file = versions[0]["files"][0]
                file_url = latest_file["url"]
                filename = latest_file["filename"]

                status.update(f"[cyan]Downloading {filename}...[/]")
                jar_resp = await client.get(file_url)
                jar_resp.raise_for_status()
                plugins_dir = self.server_dir / "plugins"
                plugins_dir.mkdir(exist_ok=True)
                (plugins_dir / filename).write_bytes(jar_resp.content)
                self.refresh_plugins()
                status.update(f"[bold green]Installed {filename} into plugins/![/]")
        except Exception as e:
            status.update(f"[red]Download error: {e}[/]")

    def is_eula_accepted(self) -> bool:
        eula_file = self.server_dir / "eula.txt"
        if not eula_file.exists():
            return False
        content = eula_file.read_text(encoding="utf-8", errors="ignore").lower()
        return "eula=true" in content

    @work
    async def start_server(self) -> None:
        log = self.query_one("#console", RichLog)
        if not self.server_dir:
            log.write("[bold red]Cannot start: kernel not found[/]")
            return
        if self.process and self.process.returncode is None:
            log.write("[yellow]Server is already running[/]")
            return

        if not self.is_eula_accepted():
            accepted = await self.push_screen_wait(EulaModal())
            if accepted:
                eula_file = self.server_dir / "eula.txt"
                eula_file.write_text("eula=true\n", encoding="utf-8")
                log.write("[green]EULA accepted and saved to eula.txt[/]")
            else:
                log.write("[red]EULA declined. Server start cancelled[/]")
                return

        log.write(f"[bold green]Starting {JAR_NAME} ({RAM_MAX} RAM) on Java 25...[/]")
        self.process = await asyncio.create_subprocess_exec(
            "java", f"-Xms{RAM_MIN}", f"-Xmx{RAM_MAX}", "-jar", JAR_NAME, "nogui",
            cwd=self.server_dir,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self.read_logs()

    @work(exclusive=False)
    async def read_logs(self) -> None:
        log = self.query_one("#console", RichLog)
        while self.process and self.process.stdout:
            line = await self.process.stdout.readline()
            if not line:
                break
            log.write(line.decode("utf-8", errors="replace").rstrip())

        log.write("[bold yellow]Server process finished.[/]")

    async def send_command(self, cmd: str) -> None:
        log = self.query_one("#console", RichLog)
        if self.process and self.process.returncode is None and self.process.stdin:
            self.process.stdin.write(f"{cmd}\n".encode("utf-8"))
            await self.process.stdin.drain()
            log.write(f"[cyan]> {cmd}[/]")
        else:
            log.write("[red]Error: Server is offline.[/]")

    @work
    async def restart_server(self) -> None:
        log = self.query_one("#console", RichLog)
        if self.process and self.process.returncode is None:
            log.write("[cyan]Restarting server...[/]")
            await self.send_command("stop")
            await self.process.wait()
        self.start_server()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        log = self.query_one("#console", RichLog)

        if btn_id == "btn_start":
            self.start_server()
        elif btn_id == "btn_restart":
             self.restart_server()
        elif btn_id == "btn_stop":
            await self.send_command("stop")
        elif btn_id == "btn_kill":
            if self.process and self.process.returncode is None:
                self.process.kill()
                log.write("[bold red]Server killed forcefully![/]")
        elif btn_id == "btn_exit":
            if self.process and self.process.returncode is None:
                log.write("[yellow]Stop the server first before exiting![/]")
            else:
                self.exit()
        elif btn_id == "btn_refresh_plugins":
            self.refresh_plugins()

        elif btn_id == "btn_search_plugin":
            self.search_plugins()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "cmd_input":
            cmd = event.value.strip()
            if cmd:
                await self.send_command(cmd)
            event.input.value = ""
        elif event.input.id == "plugin_search_input":
            self.search_plugins()


if __name__ == "__main__":
    app = MinecraftPanel()
    app.run()
