"""Front matter and Part I: Coding."""
from reportlab.platypus import PageBreak, Spacer, CondPageBreak
from engine import P, H2, H3, bullets, code, callout, table, figure, chapter, Heading
import diagrams as dg

PART1 = "Part I \u2014 Thinking Like a Coder"


def front_matter():
    s = []
    s += chapter("Welcome", "Start Here: How This Book Works")
    s.append(P("You said you want to <b>build the impossible</b>. Good. Every piece of software you use, "
               "from the apps on your phone to the systems that keep banks safe, was once \"impossible\" "
               "to the person who hadn't learned how yet. This handbook takes you from <i>zero</i> to "
               "writing real programs and understanding how professional, <b>ethical</b> hackers find and "
               "fix security holes.", "lead"))
    s.append(P("No experience is assumed. If you can use a web browser and type, you can do this. Every "
               "chapter explains the idea in plain English first, shows you a picture of it, and then lets "
               "you try it yourself."))
    s.append(H2("Who this book is for"))
    s.append(bullets([
        "Complete beginners who have never written a line of code.",
        "Curious people who want to know how hackers think, and how to defend against them.",
        "Anyone considering a career in software or cybersecurity.",
        "Students, career changers, and parents who want to learn alongside their kids.",
    ]))
    s.append(H2("How the book is organized"))
    s.append(table([
        ["Part", "What you'll learn", "Chapters"],
        ["I. Thinking Like a Coder", "How computers work, Python, data, debugging, Git, the web, databases", "1\u20138"],
        ["II. Becoming an Ethical Hacker", "Ethics and law, security fundamentals, networking, Linux, the hacking "
         "process, web vulnerabilities, passwords, social engineering, tools, labs, reports, careers", "9\u201320"],
        ["Appendices", "Cheat sheets, glossary, resources, and the Ethical Hacker's Pledge", "A\u2013D"],
    ], widths=[0.27, 0.58, 0.15]))
    s.append(P("Read Part I before Part II. Hacking is mostly <i>understanding how things work better than "
               "the people who built them</i>, and that starts with code."))
    s.append(H2("The icons in this book"))
    s.append(callout("tip", "Shortcuts and good habits that save you time."))
    s.append(callout("remember", "The key ideas. If you remember nothing else from a section, remember these."))
    s.append(callout("warning", "Mistakes that can break things, lose data, or get you in trouble."))
    s.append(callout("legal", "Where the law comes in. Ethical hacking is only ethical with permission."))
    s.append(callout("try", "A small hands-on exercise. Do them! Reading about code is like reading about swimming."))
    s.append(callout("jargon", "A technical word, translated into normal language."))
    s.append(H2("The golden rule"))
    s.append(callout("legal", "<b>Only test systems you own or have written permission to test.</b> "
                     "Everything in Part II is taught so you can defend systems and practise legally in your "
                     "own lab or on platforms built for it. Breaking into systems without permission is a "
                     "crime in nearly every country, even if you \"didn't do anything\" once you were in."))
    s.append(P("This book is educational and is not legal advice. Laws differ between countries; if you're "
               "unsure, ask a qualified professional before you test anything."))
    s.append(PageBreak())
    return s


def ch1():
    s = chapter(1, "What Is Code, Really?", PART1)
    s.append(P("A computer is an extremely fast, extremely obedient, and extremely literal machine. It does "
               "<b>exactly</b> what it is told, nothing more and nothing less. <b>Code</b> is simply a list of "
               "instructions written in a language that both you and the computer can understand.", "lead"))
    s.append(P("Think of a recipe. \"Crack two eggs. Whisk them. If the mixture is lumpy, whisk more.\" A "
               "program is a recipe for a computer, with one difference: a computer will never guess what "
               "you meant. If you forget to say \"crack the eggs first\", it will happily whisk them in their "
               "shells."))
    s.append(H2("The four parts of every computer"))
    s.append(figure(dg.computer_model(), "Figure 1-1. Input, processing, memory, storage and output: the "
                    "skeleton of every computer."))
    s.append(table([
        ["Part", "Plain-English job", "Why hackers care"],
        ["CPU", "Follows instructions one after another, billions per second", "Exploits trick the CPU into "
         "running the attacker's instructions"],
        ["Memory (RAM)", "Short-term workspace; wiped when power goes off", "Passwords and keys sometimes "
         "linger here; memory bugs are a classic attack"],
        ["Storage", "Long-term files: SSD or hard drive", "Where data lives; forensics investigators dig here"],
        ["Input / Output", "Keyboard, screen, network card...", "The network is just another input; attackers "
         "send crafted input"],
    ], widths=[0.17, 0.4, 0.43]))
    s.append(H2("Everything is numbers: binary"))
    s.append(P("Deep down, computers only understand two states: electricity <b>on</b> or <b>off</b>, written "
               "as <b>1</b> and <b>0</b>. Each 1 or 0 is a <b>bit</b>. Eight bits make a <b>byte</b>, which "
               "can hold a number from 0 to 255. Letters, colours, music and video are all just numbers stored "
               "as bytes."))
    s.append(figure(dg.binary_13(), "Figure 1-2. Reading binary: add up the place values where the bit is 1."))
    s.append(callout("jargon", "<b>Hexadecimal</b> (\"hex\") is a shorthand for binary that hackers see "
                     "constantly. It counts 0\u20139 then A\u2013F, so one hex digit = 4 bits. The byte "
                     "<font name='Mono'>11111111</font> is <font name='Mono'>FF</font> in hex and 255 in "
                     "decimal. Colours like <font name='Mono'>#FF0000</font> (pure red) are hex."))
    s.append(H2("Programming languages: different tools, same idea"))
    s.append(P("Computers run <i>machine code</i>, raw numbers that are miserable for humans to write. "
               "Programming languages let us write readable instructions that get translated for the machine. "
               "You don't need to learn them all. Learn one well, and the rest get much easier."))
    s.append(table([
        ["Language", "Best for", "Security use", "Beginner-friendly?"],
        ["<b>Python</b>", "Automation, data, scripting, AI", "Writing your own tools, exploits, parsers",
         "\u2605\u2605\u2605\u2605\u2605 start here"],
        ["<b>JavaScript</b>", "Websites and web apps", "Understanding XSS and web attacks", "\u2605\u2605\u2605\u2605"],
        ["<b>Bash</b>", "Controlling Linux from the command line", "Gluing tools together, automation",
         "\u2605\u2605\u2605"],
        ["<b>SQL</b>", "Asking databases for data", "Understanding SQL injection", "\u2605\u2605\u2605\u2605"],
        ["<b>C / C++</b>", "Operating systems, games, devices", "Memory bugs, reverse engineering, malware analysis",
         "\u2605\u2605"],
        ["<b>Go / Rust</b>", "Fast, modern tools and servers", "Many modern security tools are written in these",
         "\u2605\u2605\u2605"],
    ], widths=[0.16, 0.3, 0.34, 0.2]))
    s.append(callout("remember", "This book uses <b>Python</b> because it reads almost like English, it's free, "
                     "it runs everywhere, and it is the most popular language in cybersecurity for writing "
                     "quick tools."))
    s.append(PageBreak())
    return s


def ch2():
    s = chapter(2, "Setting Up Your Workshop", PART1)
    s.append(P("Before you build anything, you need tools. The good news: every tool in this chapter is free.",
               "lead"))
    s.append(H2("The three tools you need"))
    s.append(bullets([
        "<b>Python 3</b>: the language itself. Download it from <font name='Mono'>python.org</font>. On Windows, "
        "tick <b>\"Add Python to PATH\"</b> during install. Macs and Linux usually have it already.",
        "<b>A code editor</b>: <b>Visual Studio Code</b> (VS Code) is free and popular. Install the "
        "\"Python\" extension inside it.",
        "<b>A terminal</b>: a window where you type commands. Windows: \"Terminal\" or PowerShell. "
        "Mac: \"Terminal\". Linux: \"Terminal\". VS Code also has one built in (View \u2192 Terminal).",
    ]))
    s.append(H2("Check that Python works"))
    s.append(P("Open a terminal and type the following, then press Enter. (On some systems the command is "
               "<font name='Mono'>python</font> instead of <font name='Mono'>python3</font>.)"))
    s.append(code("""
$ python3 --version
Python 3.13.1
""", "terminal  (the $ is the prompt; don't type it)"))
    s.append(H2("Your first program"))
    s.append(P("Create a folder called <font name='Mono'>code</font>. In VS Code, open the folder and create a "
               "new file called <font name='Mono'>hello.py</font>. Type this in:"))
    s.append(code("""
# hello.py - my first program. Lines starting with # are comments.
name = input("What's your name? ")
print("Hello, " + name + "! Welcome to coding.")
""", "hello.py"))
    s.append(P("Save it, then run it from the terminal inside that folder:"))
    s.append(code("""
$ python3 hello.py
What's your name? Ada
Hello, Ada! Welcome to coding.
"""))
    s.append(callout("remember", "That's it. You're a programmer now. Everything else is learning more "
                     "words and better ways to combine them."))
    s.append(H2("Terminal survival kit"))
    s.append(P("You'll use the terminal constantly, especially in Part II. Here are the commands you need on "
               "day one:"))
    s.append(table([
        ["What you want", "Mac / Linux", "Windows PowerShell"],
        ["Where am I?", "pwd", "pwd"],
        ["List files here", "ls -la", "ls  (or dir)"],
        ["Go into a folder", "cd code", "cd code"],
        ["Go up one folder", "cd ..", "cd .."],
        ["Make a folder", "mkdir projects", "mkdir projects"],
        ["Show a file's contents", "cat hello.py", "cat hello.py"],
        ["Clear the screen", "clear", "cls"],
        ["Stop a running program", "Ctrl + C", "Ctrl + C"],
        ["Repeat a previous command", "\u2191 (up arrow)", "\u2191 (up arrow)"],
    ], widths=[0.36, 0.32, 0.32], mono_cols=(1, 2)))
    s.append(callout("tip", "Press <b>Tab</b> to auto-complete file and folder names. It saves typing and "
                     "prevents typos. Professionals hit Tab constantly."))
    s.append(PageBreak())
    return s


def ch3():
    s = chapter(3, "Python Basics: Your First Real Programs", PART1)
    s.append(P("Every program, no matter how complex, is built from a handful of ideas: <b>variables</b>, "
               "<b>decisions</b>, <b>loops</b> and <b>functions</b>. Master these four and you can build "
               "almost anything.", "lead"))
    s.append(H2("Variables: labelled boxes"))
    s.append(P("A <b>variable</b> is a name that points to a value. You create one with the "
               "<font name='Mono'>=</font> sign, which means \"store\" (not \"equals\")."))
    s.append(code("""
username = "ada"          # a string (text) - always in quotes
age = 36                  # an integer (whole number)
height = 1.68             # a float (decimal number)
is_admin = False          # a boolean: True or False
open_ports = [22, 80]     # a list (more in Chapter 4)

print(username, age)      # -> ada 36
age = age + 1             # take the old value, add 1, store it back
print(f"{username} is now {age}")   # an f-string -> ada is now 37
"""))
    s.append(table([
        ["Type", "Example", "What it holds"],
        ["str", "\"hello\", 'C:\\\\Users'", "Text. Single or double quotes both work."],
        ["int", "42, -7, 0", "Whole numbers"],
        ["float", "3.14, -0.5", "Numbers with a decimal point"],
        ["bool", "True, False", "Yes/no values (capital T and F!)"],
        ["list", "[1, 2, 3]", "An ordered collection"],
        ["dict", "{\"user\": \"ada\"}", "Key \u2192 value pairs"],
        ["None", "None", "\"Nothing here yet\""],
    ], widths=[0.14, 0.33, 0.53], mono_cols=(0, 1)))
    s.append(H2("Doing maths and comparing things"))
    s.append(table([
        ["Operator", "Meaning", "Example \u2192 result"],
        ["+  -  *  /", "add, subtract, multiply, divide", "7 / 2 \u2192 3.5"],
        ["//   %", "whole-number divide, remainder", "7 // 2 \u2192 3,   7 % 2 \u2192 1"],
        ["**", "power", "2 ** 8 \u2192 256"],
        ["==   !=", "is equal? is not equal?", "5 == 5 \u2192 True"],
        ["&lt;  &gt;  &lt;=  &gt;=", "less / greater (or equal)", "3 &gt; 10 \u2192 False"],
        ["and  or  not", "combine true/false checks", "True and False \u2192 False"],
    ], widths=[0.22, 0.4, 0.38], mono_cols=(0, 2)))
    s.append(callout("warning", "<font name='Mono'>=</font> stores a value; <font name='Mono'>==</font> "
                     "compares two values. Mixing them up is the most common beginner bug in every language."))
    s.append(H2("Decisions: if, elif, else"))
    s.append(P("Programs become useful when they can make choices. Python decides which block of code to run "
               "based on whether a condition is <font name='Mono'>True</font>."))
    s.append(code("""
temp = int(input("Temperature in C: "))   # input() gives text; int() makes it a number

if temp > 25:
    print("Turn on the fan")
elif temp < 15:
    print("Turn on the heater")
else:
    print("Just right!")
"""))
    s.append(figure(dg.if_flowchart(), "Figure 3-1. The same program as a flowchart. Only ONE branch ever runs."))
    s.append(callout("remember", "<b>Indentation matters in Python.</b> The 4 spaces before "
                     "<font name='Mono'>print</font> tell Python which lines belong to the "
                     "<font name='Mono'>if</font>. Get it wrong and you'll see "
                     "<font name='Mono'>IndentationError</font>."))
    s.append(H2("Loops: doing things over and over"))
    s.append(P("Computers never get bored. A <b>loop</b> repeats code, either once for each item in a "
               "collection (<font name='Mono'>for</font>) or as long as something stays true "
               "(<font name='Mono'>while</font>)."))
    s.append(code("""
names = ["Ada", "Grace", "Linus"]
for name in names:                 # runs 3 times, once per name
    print("Hello", name)

for port in range(20, 26):         # range(20, 26) -> 20, 21, 22, 23, 24, 25
    print("Checking port", port)

attempts = 0
while attempts < 3:                # keeps going while this is True
    attempts += 1                  # shorthand for attempts = attempts + 1
    print("Attempt", attempts)
"""))
    s.append(figure(dg.loop_diagram(), "Figure 3-2. How a for-loop works: take the next item, run the body, repeat."))
    s.append(callout("warning", "A <font name='Mono'>while</font> loop whose condition never becomes False "
                     "runs forever (an <i>infinite loop</i>). Press <b>Ctrl + C</b> to stop it."))
    s.append(H2("Functions: reusable recipes"))
    s.append(P("A <b>function</b> packages up code under a name so you can reuse it. You give it inputs "
               "(<b>parameters</b>) and it can hand back a result with <font name='Mono'>return</font>."))
    s.append(code("""
def password_is_strong(pw):
    \"\"\"Return True if the password passes some basic checks.\"\"\"
    long_enough = len(pw) >= 12
    has_digit = any(ch.isdigit() for ch in pw)
    has_upper = any(ch.isupper() for ch in pw)
    has_symbol = any(not ch.isalnum() for ch in pw)
    return long_enough and has_digit and has_upper and has_symbol

print(password_is_strong("hunter2"))              # False
print(password_is_strong("Correct-Horse-42!"))    # True
"""))
    s.append(callout("try", "Write a function <font name='Mono'>grade(score)</font> that returns "
                     "<font name='Mono'>\"A\"</font> for 90+, <font name='Mono'>\"B\"</font> for 80\u201389, "
                     "<font name='Mono'>\"C\"</font> for 70\u201379 and <font name='Mono'>\"F\"</font> otherwise. "
                     "Then loop over <font name='Mono'>[95, 83, 71, 40]</font> and print each grade."))
    s.append(H3("Mini-project: a number-guessing game"))
    s.append(code("""
import random                       # 'import' borrows code from Python's library

secret = random.randint(1, 100)
guesses = 0
print("I'm thinking of a number from 1 to 100.")

while True:
    guess = int(input("Your guess: "))
    guesses += 1
    if guess < secret:
        print("Higher!")
    elif guess > secret:
        print("Lower!")
    else:
        print(f"Got it in {guesses} guesses!")
        break                       # 'break' jumps out of the loop
""", "guess.py"))
    s.append(callout("tip", "The smartest strategy is to always guess the middle of what's left. That's "
                     "called <b>binary search</b>, and it finds any number from 1 to 100 in at most 7 guesses. "
                     "You just learned your first algorithm."))
    s.append(PageBreak())
    return s


def ch4():
    s = chapter(4, "Organizing Data", PART1)
    s.append(P("Real programs juggle lots of information: lists of users, logs with thousands of lines, "
               "settings for every device on a network. Python gives you containers to keep it tidy.", "lead"))
    s.append(figure(dg.data_structures(), "Figure 4-1. Lists are found by position; dictionaries are found by name."))
    s.append(H2("Lists"))
    s.append(code("""
tools = ["nmap", "git", "python"]
tools.append("curl")         # add to the end
print(tools[0])              # first item -> nmap   (counting starts at 0!)
print(tools[-1])             # last item  -> curl
print(len(tools))            # how many   -> 4
print("git" in tools)        # is it there? -> True
print(tools[1:3])            # a 'slice'  -> ['git', 'python']
"""))
    s.append(H2("Dictionaries"))
    s.append(code("""
user = {"name": "Ada", "age": 36, "admin": False}
print(user["name"])          # -> Ada
user["admin"] = True         # change a value
user["email"] = "ada@example.com"   # add a new key

for key, value in user.items():
    print(key, "=", value)
"""))
    s.append(callout("remember", "Use a <b>list</b> when order matters or items are all the same kind of "
                     "thing. Use a <b>dictionary</b> when you look things up by a name or ID."))
    s.append(H2("Reading and writing files"))
    s.append(P("Security work involves a lot of reading log files. The <font name='Mono'>with</font> statement "
               "opens a file and closes it automatically when you're done."))
    s.append(code("""
# Count failed logins in a log file (one event per line)
failed = {}
with open("auth.log") as f:
    for line in f:
        if "Failed password" in line:
            ip = line.split()[-4]               # grab the IP address field
            failed[ip] = failed.get(ip, 0) + 1

for ip, count in sorted(failed.items(), key=lambda kv: kv[1], reverse=True):
    print(f"{ip:<16} {count} failed attempts")
"""))
    s.append(P("That's a genuine blue-team tool: it spots computers that are trying to guess passwords on a "
               "server. Twelve lines of Python."))
    s.append(H2("Handling errors gracefully"))
    s.append(P("Things go wrong: files go missing, users type letters where you wanted numbers. Use "
               "<font name='Mono'>try</font>/<font name='Mono'>except</font> to catch errors instead of crashing."))
    s.append(code("""
try:
    age = int(input("Age: "))
except ValueError:
    print("That wasn't a number.")
else:
    print("Next year you'll be", age + 1)
"""))
    s.append(H2("Modules: standing on giants' shoulders"))
    s.append(P("Python comes with a huge standard library, and thousands more packages can be installed with "
               "<font name='Mono'>pip</font>. Some you'll use a lot:"))
    s.append(table([
        ["Module", "What it does", "Install?"],
        ["os, pathlib", "Work with files and folders", "built in"],
        ["socket", "Low-level network connections", "built in"],
        ["hashlib", "Hashing (fingerprints of data)", "built in"],
        ["json, csv", "Read and write common data formats", "built in"],
        ["re", "Regular expressions: powerful text search", "built in"],
        ["requests", "Talk to websites and APIs easily", "pip install requests"],
        ["scapy", "Build and inspect network packets", "pip install scapy"],
    ], widths=[0.2, 0.5, 0.3], mono_cols=(0, 2)))
    s.append(callout("tip", "Create a <b>virtual environment</b> per project so packages don't clash: "
                     "<font name='Mono'>python3 -m venv .venv</font>, then activate it with "
                     "<font name='Mono'>source .venv/bin/activate</font> (Mac/Linux) or "
                     "<font name='Mono'>.venv\\Scripts\\activate</font> (Windows)."))
    s.append(callout("warning", "Only install packages you trust, and check the spelling. Attackers publish "
                     "look-alike packages (\"typosquatting\", e.g. <font name='Mono'>reqeusts</font>) that "
                     "contain malware. This is a real supply-chain attack."))
    s.append(PageBreak())
    return s


def ch5():
    s = chapter(5, "Debugging & Problem Solving", PART1)
    s.append(P("Here's a secret: professional programmers spend more time <b>fixing</b> code than writing it. "
               "Bugs aren't a sign you're bad at this. They're the job. The skill is fixing them calmly and "
               "systematically.", "lead"))
    s.append(H2("Read the error message (really read it)"))
    s.append(P("Python's error messages, called <b>tracebacks</b>, tell you exactly where things broke. Read "
               "them from the <b>bottom up</b>: the last line says <i>what</i> went wrong, the lines above say "
               "<i>where</i>."))
    s.append(code("""
Traceback (most recent call last):
  File "/home/ada/code/scan.py", line 12, in <module>     <- WHERE: file and line number
    print("Open ports: " + count)
          ~~~~~~~~~~~~~~^~~~~~~
TypeError: can only concatenate str (not "int") to str    <- WHAT: the actual problem
""", "a traceback"))
    s.append(P("Translation: \"On line 12 you tried to glue text and a number together with +.\" The fix is "
               "<font name='Mono'>str(count)</font> or an f-string: "
               "<font name='Mono'>print(f\"Open ports: {count}\")</font>."))
    s.append(table([
        ["Error", "Usually means"],
        ["SyntaxError", "A typo in the grammar: missing colon, bracket or quote"],
        ["IndentationError", "Spaces at the start of a line are wrong"],
        ["NameError", "You used a variable before creating it, or misspelled it"],
        ["TypeError", "Mixing incompatible types (text + number) or wrong arguments"],
        ["IndexError", "Asked for list item [5] when the list is shorter"],
        ["KeyError", "Asked a dictionary for a key that isn't there"],
        ["FileNotFoundError", "Wrong file name or you're in the wrong folder"],
        ["ModuleNotFoundError", "Package not installed (or not in your virtual environment)"],
    ], widths=[0.3, 0.7], mono_cols=(0,)))
    s.append(H2("The debug loop"))
    s.append(figure(dg.debug_loop(), "Figure 5-1. A repeatable process beats random guessing every time."))
    s.append(H2("Five techniques that always work"))
    s.append(bullets([
        "<b>Print everything.</b> Add <font name='Mono'>print(variable)</font> lines to see what your program "
        "is actually doing, not what you think it's doing.",
        "<b>Rubber-duck it.</b> Explain your code, line by line, out loud, to a rubber duck (or a patient "
        "friend). You'll often hear the bug as you say it.",
        "<b>Shrink the problem.</b> Delete or comment out code until you have the smallest program that still "
        "breaks.",
        "<b>Search the exact error.</b> Copy the last line of the traceback into a search engine. Someone has "
        "hit it before.",
        "<b>Take a break.</b> Seriously. Your brain keeps working on it in the background.",
    ]))
    s.append(H2("Think before you type: pseudocode"))
    s.append(P("Before writing real code, write the steps in plain English. This is called <b>pseudocode</b>, "
               "and it separates <i>solving the problem</i> from <i>remembering the syntax</i>."))
    s.append(code("""
GOAL: find which of my servers are reachable

for each server in my list:
    try to connect to it
    if it answers within 2 seconds:
        mark it "up"
    otherwise:
        mark it "down"
print a summary
""", "pseudocode"))
    s.append(callout("remember", "Big problems are just small problems stacked up. Break every task into "
                     "steps small enough that each one is obvious."))
    s.append(PageBreak())
    return s


def ch6():
    s = chapter(6, "Git & GitHub: Never Lose Your Work", PART1)
    s.append(P("<b>Git</b> is a time machine for your code. It saves snapshots (called <b>commits</b>) so you "
               "can see what changed, undo mistakes, and work with others without overwriting each other. "
               "<b>GitHub</b> is a website that hosts Git projects online.", "lead"))
    s.append(figure(dg.git_flow(), "Figure 6-1. The Git workflow: edit, stage, commit, push."))
    s.append(H2("Your first repository"))
    s.append(code("""
$ git config --global user.name "Your Name"      # one-time setup
$ git config --global user.email "you@example.com"

$ mkdir my-tools && cd my-tools
$ git init                     # turn this folder into a repository
$ echo 'print("hi")' > hi.py
$ git status                   # what's changed?
$ git add hi.py                # stage the file
$ git commit -m "Add hi script"   # take the snapshot
$ git log --oneline            # see your history
"""))
    s.append(table([
        ["Command", "What it does"],
        ["git clone &lt;url&gt;", "Download a copy of a project"],
        ["git status", "Show what's changed and what's staged"],
        ["git add &lt;file&gt;  /  git add .", "Stage one file / everything"],
        ["git commit -m \"msg\"", "Save a snapshot with a message"],
        ["git log --oneline", "Show the history"],
        ["git diff", "Show exact line changes not yet staged"],
        ["git branch &lt;name&gt;; git switch &lt;name&gt;", "Create and move to a parallel line of work"],
        ["git pull  /  git push", "Get others' changes / send yours"],
    ], widths=[0.42, 0.58], mono_cols=(0,)))
    s.append(callout("warning", "<b>Never commit passwords, API keys or private keys.</b> Git remembers "
                     "<i>everything</i>, even after you delete the file, and bots scan public GitHub for "
                     "leaked secrets within minutes. Put secrets in a <font name='Mono'>.env</font> file and list "
                     "it in <font name='Mono'>.gitignore</font>. If you leak one, assume it's compromised: revoke "
                     "and replace it."))
    s.append(callout("tip", "Your GitHub profile becomes your portfolio. Small, well-explained tools "
                     "(a log analyzer, a port checker for your lab) impress employers far more than a "
                     "certificate alone."))
    s.append(PageBreak())
    return s


def ch7():
    s = chapter(7, "How the Web Works", PART1)
    s.append(P("Most hacking today is web hacking, because most software today is web software. To break (and "
               "fix) websites, you need to know what really happens when you type an address and press Enter.",
               "lead"))
    s.append(figure(dg.client_server(), "Figure 7-1. The client asks, the server answers. That's the whole web."))
    s.append(H2("The HTTP conversation"))
    s.append(P("Browsers and servers talk using <b>HTTP</b> (HyperText Transfer Protocol). <b>HTTPS</b> is the "
               "same conversation inside an encrypted tunnel. Every exchange is a <b>request</b> and a "
               "<b>response</b>, and both are just text."))
    s.append(code("""
GET /search?q=python HTTP/1.1          <- method, path (+ query string), version
Host: www.example.com                  <- headers: extra information
User-Agent: Mozilla/5.0 ...
Cookie: session=8f3b2c...              <- proves you're logged in

HTTP/1.1 200 OK                        <- status code
Content-Type: text/html
Set-Cookie: theme=dark

<!DOCTYPE html><html> ...page...</html>   <- the body
""", "a request (top) and response (bottom)"))
    s.append(table([
        ["Method", "Used for"],
        ["GET", "Fetch something (data is in the URL, so never send passwords with GET)"],
        ["POST", "Send data, e.g. a login form or upload"],
        ["PUT / PATCH", "Replace / update something"],
        ["DELETE", "Remove something"],
    ], widths=[0.22, 0.78], mono_cols=(0,)))
    s.append(table([
        ["Status code", "Meaning", "Hacker's note"],
        ["200 OK", "Success", ""],
        ["301 / 302", "Redirect elsewhere", "Open redirects can aid phishing"],
        ["401 Unauthorized", "You need to log in", ""],
        ["403 Forbidden", "Logged in, but not allowed", "Try: is it enforced everywhere?"],
        ["404 Not Found", "Nothing here", "Scanners look for hidden pages that aren't 404"],
        ["500 Server Error", "The server crashed handling your request", "Unexpected input caused a bug: investigate"],
    ], widths=[0.22, 0.38, 0.4]))
    s.append(callout("remember", "<b>Never trust the client.</b> Everything the browser sends (form fields, "
                     "cookies, headers, hidden inputs) can be changed by the user with free tools. Every "
                     "security check must happen on the server."))
    s.append(H2("The three languages of a web page"))
    s.append(figure(dg.web_layers(), "Figure 7-2. HTML builds it, CSS styles it, JavaScript makes it move."))
    s.append(code("""
<!DOCTYPE html>
<html>
  <head>
    <title>My First Page</title>
    <style> h1 { color: navy; } </style>              <!-- CSS -->
  </head>
  <body>
    <h1>Hello, web!</h1>                              <!-- HTML -->
    <button onclick="alert('You clicked!')">Click me</button>   <!-- JavaScript -->
  </body>
</html>
""", "index.html  (open it in any browser)"))
    s.append(callout("try", "Right-click any web page and choose <b>Inspect</b>. You're now looking at the "
                     "browser's <b>Developer Tools</b>. Click the <b>Network</b> tab and reload the page to watch "
                     "every request and response fly past. This is the first tool every web hacker learns."))
    s.append(H2("APIs and JSON: websites for programs"))
    s.append(P("An <b>API</b> is a door that lets programs talk to a server directly, usually sending data as "
               "<b>JSON</b>, which looks just like a Python dictionary."))
    s.append(code("""
import requests     # pip install requests

r = requests.get("https://api.github.com/repos/python/cpython")
print(r.status_code)              # 200
data = r.json()                   # JSON -> Python dictionary
print(data["full_name"], "has", data["stargazers_count"], "stars")
"""))
    s.append(PageBreak())
    return s


def ch8():
    s = chapter(8, "Databases & SQL", PART1)
    s.append(P("Almost every app stores its data in a <b>database</b>: users, passwords (hashed, hopefully), "
               "orders, messages. Most use <b>SQL</b> (Structured Query Language) to ask for it. Learning SQL "
               "is essential for understanding one of the most famous attacks of all: SQL injection.", "lead"))
    s.append(figure(dg.sql_table(), "Figure 8-1. A database table is like a spreadsheet with strict rules."))
    s.append(H2("The four SQL commands you'll see most (CRUD)"))
    s.append(code("""
-- Create
INSERT INTO users (username, email, is_admin) VALUES ('alan', 'alan@example.com', 0);

-- Read
SELECT username, email FROM users WHERE is_admin = 0 ORDER BY username;

-- Update
UPDATE users SET email = 'ada@newmail.com' WHERE id = 1;

-- Delete
DELETE FROM users WHERE id = 3;
""", "SQL  (-- starts a comment)"))
    s.append(callout("warning", "An <font name='Mono'>UPDATE</font> or <font name='Mono'>DELETE</font> "
                     "without a <font name='Mono'>WHERE</font> clause changes <b>every row in the table</b>. "
                     "Always write the WHERE first."))
    s.append(H2("Using a database from Python, safely"))
    s.append(P("Python includes <font name='Mono'>sqlite3</font>, a small database that lives in a single file, "
               "which makes it perfect for learning. Note the <font name='Mono'>?</font> placeholders: they're "
               "the most important habit in this chapter."))
    s.append(code("""
import sqlite3

db = sqlite3.connect("app.db")
db.execute("CREATE TABLE IF NOT EXISTS users "
           "(id INTEGER PRIMARY KEY, username TEXT, email TEXT)")
db.execute("INSERT INTO users (username, email) VALUES (?, ?)", ("ada", "ada@example.com"))
db.commit()

name = input("Look up user: ")
# SAFE: the ? keeps the user's input as DATA, never as SQL code
row = db.execute("SELECT id, email FROM users WHERE username = ?", (name,)).fetchone()
print(row if row else "No such user")
""", "users.py"))
    s.append(callout("remember", "<b>Always use parameterized queries</b> (the <font name='Mono'>?</font> "
                     "placeholders). Never build SQL by gluing strings together with + or f-strings. "
                     "Chapter 14 shows exactly what goes wrong if you do."))
    s.append(callout("try", "Add a second user, then write a query that counts the users: "
                     "<font name='Mono'>SELECT COUNT(*) FROM users</font>. Print the result from Python."))
    s.append(PageBreak())
    return s


def part1():
    out = []
    for f in (ch1, ch2, ch3, ch4, ch5, ch6, ch7, ch8):
        out += f()
    return out
