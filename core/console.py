"""Console banner, ANSI colours and the timestamped log() helper."""

import os
import datetime


class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    CYAN    = "\033[96m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    RED     = "\033[91m"
    MAGENTA = "\033[95m"
    BLUE    = "\033[94m"
    WHITE   = "\033[97m"
    DIM     = "\033[2m"


def log(action: str, detail: str = "", color: str = C.GREEN):
    now = datetime.datetime.now().strftime("%H:%M:%S")
    tag = f"{C.DIM}[{C.RESET}{C.WHITE}{now}{C.RESET}{C.DIM}]{C.RESET}"
    print(f"{tag} {color}{C.BOLD}{action}{C.RESET} {C.DIM}{detail}{C.RESET}")


def clear_console():
    os.system('cls' if os.name == 'nt' else 'clear')


def print_banner():
    banner = f"""
{C.CYAN}{C.BOLD}
 ███████╗██╗      ██████╗ ████████╗    ██████╗  ██████╗ ████████╗
 ██╔════╝██║     ██╔═══██╗╚══██╔══╝    ██╔══██╗██╔═══██╗╚══██╔══╝
 ███████╗██║     ██║   ██║   ██║       ██████╔╝██║   ██║   ██║   
 ╚════██║██║     ██║   ██║   ██║       ██╔══██╗██║   ██║   ██║   
 ███████║███████╗╚██████╔╝   ██║       ██████╔╝╚██████╔╝   ██║   
 ╚══════╝╚══════╝ ╚═════╝    ╚═╝       ╚═════╝  ╚═════╝    ╚═╝   
{C.RESET}{C.DIM}{'─' * 65}{C.RESET}
"""
    print(banner)
