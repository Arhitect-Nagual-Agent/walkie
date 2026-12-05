"""Russian (русский): walkie's own phrases in Russian. Its words for walkie's checks are built into walkie.brain and
walkie.radio, as English's are; this file only says walkie's phrases (WORDS["said"], walkie/lang/__init__.py)."""

WORDS = {
    "said": {
        "Yes?": "Слушаю.",
        "One sec.": "Секунду.",
        "Over.": "До связи.",
        "I'm here.": "На связи.",
        "Go ahead.": "Диктуй.",
        "Okay, I'll keep quiet for an hour.": "Хорошо, час молчу.",
        "Okay, I'm talking again.": "Хорошо, снова говорю.",
        "Okay, dropped.": "Хорошо, отменил.",
        "Sent to {name}.": "Отправил в {name}.",
        "Queued for {name}, after its turn.": "{name} занят — получит после текущего хода.",
        "Stopped {name}.": "Остановил {name}.",
        "Typed into {name} — send it when you're ready.": "Набрал в {name} — отправишь сам.",
        "Send that to {name}?": "Отправить это в {name}?",
        "Send to {name}: {rest}": "Отправить в {name}: {rest}",
        "Which session?": "Какую сессию?",
        "What should I tell {name}?": "Что передать в {name}?",
        "Stop {name}?": "Остановить {name}?",
        "Run /{command} in {name}?": "Выполнить /{command} в {name}?",
        "{name} is done: {rest}": "{name}: готово — {rest}",
        "{name} is done.": "{name}: готово.",
        "{name} is waiting for you: {rest}": "{name} ждёт тебя: {rest}",
        "{name} is waiting for you.": "{name} ждёт тебя.",
        "My brain isn't answering right now, so I did nothing.": "Мозг сейчас не отвечает — я ничего не сделал.",
        "My Claude subscription has hit its limit, so I did nothing.":
            "Лимит подписки Claude исчерпан — я ничего не сделал.",
        "I couldn't hear that — the speech recognition failed. Say it again?":
            "Не расслышал — распознавание не сработало. Повтори?",
        "File access is off. Only the keyboard turns it back on: walkie files on.":
            "Доступ к файлам закрыт. Открыть можно только с клавиатуры: walkie files on.",
        "Now I think on {model}.": "Теперь думаю на {model}.",
        "To go back, say: think on {model}.": "Вернуть: скажи «думай на {model}».",
        "I already think on {model}.": "Я и так думаю на {model}.",
        "I asked the senior. I'll tell you when it answers.": "Спросил старшего. Скажу, когда ответит.",
        "The senior: {rest}": "Старший: {rest}",
        "The rest is in the note.": "Остальное — в заметке.",
        "Saved all files.": "Сохранил все файлы.",
        "Already sent that to {name}.": "Это уже ушло в {name}.",
        "That's the end of it.": "На этом всё.",
        "There's nothing left of it.": "Больше ничего нет.",
        "I haven't said anything yet.": "Я ещё ничего не говорил.",
    },
}
