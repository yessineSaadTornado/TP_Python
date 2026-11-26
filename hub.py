# Deadline Hub (simple version)
# One file, no database: tasks are saved in a text file called tasks.json.

import json                          # lets us save/load data as text
import os                            # lets us check if a file exists
from datetime import date, datetime  # to work with dates

FILE_NAME = "tasks.json"             # the file where tasks are saved


# ---------- SAVING AND LOADING ----------

def load_tasks():
    # If the file does not exist yet, start with an empty list.
    if not os.path.exists(FILE_NAME):
        return []
    # Otherwise open the file and read the list of tasks inside it.
    with open(FILE_NAME, "r", encoding="utf-8") as file:
        return json.load(file)


def save_tasks(tasks):
    # Write the list of tasks into the file (this replaces the old content).
    with open(FILE_NAME, "w", encoding="utf-8") as file:
        json.dump(tasks, file, indent=4, ensure_ascii=False)


# ---------- SMALL HELPERS ----------

def days_left(task):
    # Turn the deadline text "2026-12-31" into a real date.
    deadline = datetime.strptime(task["deadline"], "%Y-%m-%d").date()
    # Number of days between today and the deadline (negative = late).
    return (deadline - date.today()).days


def get_score(task):
    # The higher the score, the more urgent the task.
    if task["done"]:
        return -1                              # finished tasks go to the bottom
    urgency = 10 - days_left(task)             # closer deadline = bigger number
    if urgency > 10:
        urgency = 10                           # maximum urgency is 10
    if urgency < 0:
        urgency = 0                            # far deadline = no urgency
    # Urgency counts the most, then the priority you chose, then the difficulty.
    return urgency * 3 + task["priority"] * 2 + task["difficulty"]


def ask_number(question, smallest, biggest):
    # Keep asking until the user types a whole number in the allowed range.
    while True:
        answer = input(question)
        if answer.isdigit() and smallest <= int(answer) <= biggest:
            return int(answer)
        print("Please type a number between", smallest, "and", biggest)


def ask_date(question):
    # Keep asking until the user types a valid date like 2026-12-31.
    while True:
        answer = input(question)
        try:
            datetime.strptime(answer, "%Y-%m-%d")   # fails if the format is wrong
            return answer
        except ValueError:
            print("Wrong format. Example: 2026-12-31")


# ---------- THE FEATURES ----------

def add_task(tasks):
    title = input("Title: ")
    if title.strip() == "":                         # an empty title is not allowed
        print("The title cannot be empty.")
        return
    # Each task is a dictionary: a small box of named values.
    task = {
        "title": title,
        "type": input("Type (devoir / projet / examen): "),
        "deadline": ask_date("Deadline (YYYY-MM-DD): "),
        "priority": ask_number("Priority (1=low, 2=medium, 3=high): ", 1, 3),
        "difficulty": ask_number("Difficulty (1 to 5): ", 1, 5),
        "done": False,                              # a new task is not finished
    }
    tasks.append(task)                              # add it to the list
    save_tasks(tasks)                               # save to the file
    print("Task added!")


def show_tasks(tasks):
    if len(tasks) == 0:
        print("No tasks yet.")
        return
    # Sort so the most urgent task comes first.
    tasks.sort(key=get_score, reverse=True)
    print()
    number = 1
    for task in tasks:
        status = "DONE" if task["done"] else "to do"
        print(number, "-", task["title"], "|", task["type"],
              "| deadline:", task["deadline"],
              "| days left:", days_left(task), "|", status)
        number = number + 1


def choose_task(tasks):
    # Show the list and ask which task the user means (returns its position).
    show_tasks(tasks)
    if len(tasks) == 0:
        return None
    number = ask_number("Task number: ", 1, len(tasks))
    return number - 1                               # lists start at 0, so subtract 1


def mark_done(tasks):
    position = choose_task(tasks)
    if position is not None:
        tasks[position]["done"] = True
        save_tasks(tasks)
        print("Task marked as done!")


def delete_task(tasks):
    position = choose_task(tasks)
    if position is not None:
        tasks.pop(position)                         # remove it from the list
        save_tasks(tasks)
        print("Task deleted.")


def show_stats(tasks):
    total = len(tasks)
    done = 0
    late = 0
    soon = 0
    for task in tasks:
        if task["done"]:
            done = done + 1
        elif days_left(task) < 0:
            late = late + 1                         # deadline already passed
        elif days_left(task) <= 3:
            soon = soon + 1                         # due in 3 days or less
    print("\nTotal tasks:", total)
    print("Done:", done)
    print("To do:", total - done)
    print("Due soon (3 days):", soon)
    print("Overdue:", late)
    if total > 0:
        print("Progress:", round(done / total * 100), "%")


# ---------- MAIN MENU ----------

def main():
    tasks = load_tasks()                            # load saved tasks at the start
    while True:                                     # repeat the menu until the user quits
        print("\n=== DEADLINE HUB ===")
        print("1. Add a task")
        print("2. Show tasks (most urgent first)")
        print("3. Mark a task as done")
        print("4. Delete a task")
        print("5. Statistics")
        print("0. Quit")
        choice = input("Your choice: ")
        if choice == "1":
            add_task(tasks)
        elif choice == "2":
            show_tasks(tasks)
        elif choice == "3":
            mark_done(tasks)
        elif choice == "4":
            delete_task(tasks)
        elif choice == "5":
            show_stats(tasks)
        elif choice == "0":
            print("Goodbye!")
            break                                   # leave the loop = end the program
        else:
            print("Invalid choice.")


# Start the program only when this file is run directly.
main()
