import sys
import argparse
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
import config
from agent_core import UltronAutonomousAgent

console = Console()

def display_banner():
    banner_text = f"""
    █████╗ ██╗  ████████╗██████╗  ██████╗ ███╗   ██╗
   ██╔══██╗██║  ╚══██╔══╝██╔══██╗██╔═══██╗████╗  ██║
   ███████║██║     ██║   ██████╔╝██║   ██║██╔██╗ ██║
   ██╔══██║██║     ██║   ██╔══██╗██║   ██║██║╚██╗██║
   ██║  ██║███████╗██║   ██║  ██║╚██████╔╝██║ ╚████║
   ╚═╝  ╚═╝╚══════╝╚═╝   ╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═══╝
     AUTONOMOUS EXECUTIVE AGENT (JARVIS / ULTRON)
    """
    console.print(Panel(banner_text, style="bold cyan", subtitle="Digital Marketing • AI Updates • Auto-Apply • WhatsApp"))

def interactive_menu():
    display_banner()
    agent = UltronAutonomousAgent()

    while True:
        table = Table(title="Select an Action", style="cyan")
        table.add_column("Option", style="bold green", justify="center")
        table.add_column("Command Description", style="white")

        table.add_row("1", "🔥 Run Full Autonomous Cycle (Content + Auto-Apply + Calendar)")
        table.add_row("2", "🎥 Generate Daily AI & Marketing Content (YouTube, Reels, FB)")
        table.add_row("3", "💼 Run Auto Job Hunter (LinkedIn, Indeed, WorkIndia, Apna)")
        table.add_row("4", "💬 Test WhatsApp Recruiter & Interview Auto-Scheduling")
        table.add_row("5", "🔄 Start 24/7 Autonomous Background Mode")
        table.add_row("6", "⚙️ View Active Configurations & Profile")
        table.add_row("0", "❌ Exit")

        console.print(table)
        choice = input("\nEnter choice [0-6]: ").strip()

        if choice == "1":
            agent.run_full_autonomous_cycle()
        elif choice == "2":
            package = agent.brain.generate_daily_content_package()
            console.print_json(data=package)
        elif choice == "3":
            results = agent.job_bot.run_auto_apply_cycle()
            console.print(f"[bold green]Applied to {len(results)} jobs across platforms![/bold green]")
        elif choice == "4":
            sender = input("Enter recruiter name/number: ").strip() or "HR Priyanka (TechCorp)"
            msg = input("Enter message: ").strip() or "Hi, we saw your profile for Digital Marketing & AI Developer. Are you free for an interview call?"
            resp = agent.whatsapp.process_incoming_message(sender, msg)
            console.print("\n[bold yellow]Automated WhatsApp Response Drafted:[/bold yellow]")
            console.print(Panel(resp["reply"], title="WhatsApp Outbox"))
            console.print(f"[bold green]📅 Google Calendar Slot Booked: {resp.get('scheduled')}[/bold green]\n")
        elif choice == "5":
            agent.start_24_7_daemon(interval_seconds=1800)
        elif choice == "6":
            console.print(Panel(f"Agent Name: {config.AGENT_NAME}\nOwner: {config.OWNER_NAME}\nProfile: {agent.job_bot.profile}", title="Active Configuration"))
        elif choice == "0":
            console.print("[bold red]Exiting Altron. Have a great day, Sir![/bold red]")
            sys.exit(0)
        else:
            console.print("[red]Invalid option. Please try again.[/red]")

if __name__ == "__main__":
    interactive_menu()
