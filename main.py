import sys
import logging
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
import config
from agent_core import UltronAutonomousAgent

console = Console()


def display_banner():
    banner_text = """
    ALTRON — AUTONOMOUS EXECUTIVE AGENT
    Digital Marketing • AI Updates • Career Discovery • Communications
    """
    console.print(Panel(banner_text.strip(), style="bold cyan"))


def interactive_menu():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] [%(name)s]: %(message)s",
    )
    display_banner()
    agent = UltronAutonomousAgent()

    while True:
        table = Table(title="Select an Action", style="cyan")
        table.add_column("Option", style="bold green", justify="center")
        table.add_column("Command Description", style="white")
        table.add_row("1", "Run Autonomous Cycle (Draft Content + Discover Jobs + Check Schedule)")
        table.add_row("2", "Generate Daily AI & Marketing Content Draft")
        table.add_row("3", "Discover Real Matching Jobs (Approval Required)")
        table.add_row("4", "Draft WhatsApp Recruiter Reply")
        table.add_row("5", "Start 24/7 Background Cycle")
        table.add_row("6", "View Active Non-PII Configuration")
        table.add_row("0", "Exit")
        console.print(table)

        try:
            choice = input("\nEnter choice [0-6]: ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nExiting Altron cleanly.")
            sys.exit(0)

        try:
            if choice == "1":
                agent.run_full_autonomous_cycle()
            elif choice == "2":
                package = agent.brain.generate_daily_content_package()
                console.print_json(data=package)
            elif choice == "3":
                results = agent.job_bot.run_auto_apply_cycle()
                console.print(f"[bold green]Discovered {len(results)} jobs awaiting review![/bold green]")
            elif choice == "4":
                sender = input("Enter recruiter name: ").strip() or "Recruiter"
                msg = input("Enter message: ").strip() or "Are you available for an interview?"
                resp = agent.whatsapp.process_incoming_message(sender, msg)
                console.print(Panel(resp["reply"], title=f"Draft Reply ({resp['approval_status']})"))
            elif choice == "5":
                agent.start_24_7_daemon()
            elif choice == "6":
                safe_summary = (
                    f"Agent Name: {config.AGENT_NAME}\n"
                    f"Owner: {config.OWNER_NAME}\n"
                    f"Timezone: {config.TIMEZONE}\n"
                    f"Auto Post Mode: {config.AUTO_POST_MODE}\n"
                    f"Target Roles: {', '.join(agent.job_bot.profile.get('target_roles', []))}"
                )
                console.print(Panel(safe_summary, title="Active Configuration"))
            elif choice == "0":
                sys.exit(0)
            else:
                console.print("[red]Invalid option. Please try again.[/red]")
        except Exception as exc:
            console.print(f"[red]Action failed: {exc}[/red]")


if __name__ == "__main__":
    interactive_menu()
