# Frameworks and import
from textual import work
from textual.screen import ModalScreen
import asyncio
from pathlib import Path
import psutil
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Header, Button, RichLog, Static, Input, Label

# Server Settings
SERVER_DIR = Path("/home/kpanic/Проекты/My Projects by me/Minecraft Server/Testers server")
JAR_NAME = "server.jar"
RAM_MIN = "2G"
RAM_MAX = "4G"

class EulaModal(ModalScreen[bool]):
#CSS EulaModal
    """Window for accepted EULA"""

    CSS: """
    EulaModal {
    align: centre middle;
    }
    #eula_dialog {
    width: 50;
    height: 11;
    border: thick cyan;
    background: $surface;
    padding: 1, 2;
    }
    #eula_buttons {
    margin-top: 1;
    align: centre middle;
    }
    """

    #Main code EulaModal
    def compose(self) -> ComposeResult:
      with Vertical(id="eula_dialog"):
        yield Label("Do you accept Minecraft(Microsoft) EULA\n(https://aka.ms)?")
        with Horizontal(id="eula_buttons"):
            yield Button("Accept", id="eula_yes", variant="success")
            yield Button("Deny", id="eula_no", variant="error")
    def on_button_pressed(self, event: Button.Pressed) -> None:
      self.dismiss(event.button.id == "eula_yes")

class MinecraftPanel(App): #Main code
    #CSS Main
    CSS = """
    #buttons {
        height: 3;
        margin-bottom: 1;
    }
    Button {
        margin-right: 1;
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
    """
    def __init__(self):
        super().__init__()
        self.process = None  # Java process

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Horizontal(id="buttons"):
            yield Button("Start", id="btn_start", variant="success")
            yield Button("Restart", id="btn_restart", variant="primary")
            yield Button("Stop", id="btn_stop", variant="warning")
            yield Button("Kill", id="btn_kill", variant="error")
            yield Button("Exit", id="btn_exit")

        with Horizontal(id="main_area"):
            yield RichLog(id="console", markup=True)
            with Vertical(id="stats"):
                yield Static("Status: Offline\nRAM: 0 MB / 4096 MB\nCPU: 0%", id="status_text")

        # Print commands
        yield Input(placeholder="Enter server command (e.g. op, say, stop)...", id="cmd_input")

    def on_mount(self) -> None:
        """Power on when panel ready"""
        self.set_interval(1.0, self.update_stats)

    def update_stats(self) -> None:
        """Calculating the RAM & CPU"""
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
    def is_eula_accepted(self) -> bool:
        eula_file = SERVER_DIR / "eula.txt"
        if not eula_file.exists():
            return False
        content = eula_file.read_text(encoding="utf-8", errors="ignore").lower()
        return "eula=true" in content
    @work 
    async def start_server(self) -> None:
        log = self.query_one("#console", RichLog)
        if self.process and self.process.returncode is None:
            log.write("[yellow]Server is already running[/]")
            return
        if not self.is_eula_accepted():
            accepted = await self.push_screen_wait(EulaModal())
            if accepted:
                eula_file = SERVER_DIR / "eula.txt"
                eula_file.write_text("eula=true\n", encoding="utf-8")
                log.write("[green]EULA accepted and saved on eula.txt[/]")
            else:
                log.write("[red]EULA declined. Server start cancelled[/]")
                return
    async def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        log = self.query_one("#console", RichLog)

        if btn_id == "btn_start":
            await self.start_server()
        elif btn_id == "btn_restart":
            await self.restart_server()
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

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        """Press Enter"""
        cmd = event.value.strip()
        if cmd:
            await self.send_command(cmd)
            event.input.value = ""

    async def start_server(self) -> None:
        log = self.query_one("#console", RichLog)
        if self.process and self.process.returncode is None:
            log.write("[yellow]Server is already running![/]")
            return

        log.write(f"[bold green]Starting {JAR_NAME} ({RAM_MAX} RAM) on Java 25...[/]")
        self.process = await asyncio.create_subprocess_exec(
            "java", f"-Xms{RAM_MIN}", f"-Xmx{RAM_MAX}", "-jar", JAR_NAME, "nogui",
            cwd=SERVER_DIR,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        asyncio.create_task(self.read_logs())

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

    async def restart_server(self) -> None:
        log = self.query_one("#console", RichLog)
        if self.process and self.process.returncode is None:
            log.write("[cyan]Restarting server...[/]")
            await self.send_command("stop")
            await self.process.wait()  # Wait, when world is saved
        await self.start_server()

if __name__ == "__main__":
    app = MinecraftPanel()
    app.run()
