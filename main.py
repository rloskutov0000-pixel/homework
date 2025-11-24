import telebot, sqlite3
from telebot import types
import datetime, time
import os
import schedule
import threading

bot = telebot.TeleBot('8457685429:AAHrqEybz9jUQxulTdMipNpTPx_dk0cRMMM')
ALLOWED_IDS = ['1217719334']

hw_data = {}

def init_db():
    conn = sqlite3.connect('homework.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS homework (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            photo_paths TEXT NOT NULL,
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            visible BOOLEAN DEFAULT 1
        )
    ''')
    conn.commit()
    conn.close()


init_db()


def cleanup_old_homeworks():
    try:
        today = datetime.datetime.now().strftime('%d.%m.%Y')

        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()

        cursor.execute('UPDATE homework SET visible = 0 WHERE date <= ?', (today,))

        conn.commit()
        conn.close()

        print(f"✅ Автоочистка выполнена в {datetime.datetime.now()}. Скрыты ДЗ до {today}")

    except Exception as e:
        print(f"❌ Ошибка при автоочистке: {e}")


def schedule_cleanup():
    schedule.every().day.at("06:00").do(cleanup_old_homeworks)

    while True:
        schedule.run_pending()
        time.sleep(60)


cleanup_thread = threading.Thread(target=schedule_cleanup, daemon=True)
cleanup_thread.start()

@bot.message_handler(commands=['start'])
def start(message):
    bot.send_message(message.chat.id, 'Данный бот создан специально для рассылки внутри класса.')

@bot.message_handler(commands=['new_hw'])
def new_hw(message):
    if str(message.from_user.id) in ALLOWED_IDS:
        hw_data[message.chat.id] = {
            'step': 'waiting_date',
            'photos': []
        }
        bot.send_message(message.chat.id,
                         'Начался процесс добавления домашнего задания...\n\n'
                         '📅 Шаг 1/3: Введите дату, на которую задано ДЗ (в формате ДД.ММ.ГГГГ):')
    else:
        bot.send_message(message.chat.id, 'У Вас отсутствуют права на использование данной команды.')


@bot.message_handler(commands=['list_hw'])
def list_homework(message):
    conn = sqlite3.connect('homework.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, date, comment, photo_paths FROM homework ORDER BY date')
    homeworks = cursor.fetchall()
    conn.close()

    if not homeworks:
        bot.send_message(message.chat.id, '📭 Нет сохраненных домашних заданий.')
        return

    response = '📚 Список домашних заданий:\n\n'
    for hw in homeworks:
        photo_count = len(hw[3].split(',')) if hw[3] else 0
        response += f'#{hw[0]} 📅 {hw[1]}\n'
        response += f'   📷 Фото: {photo_count} шт.\n'
        if hw[2]:
            response += f'   💬 {hw[2]}\n'
        response += '─' * 20 + '\n'

    bot.send_message(message.chat.id, response)


@bot.message_handler(commands=['show_hw'])
def show_homework(message):
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.send_message(message.chat.id, 'Использование: /show_hw <номер>')
            return

        hw_id = int(parts[1])

        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('SELECT date, photo_paths, comment FROM homework WHERE id = ?', (hw_id,))
        homework = cursor.fetchone()
        conn.close()

        if not homework:
            bot.send_message(message.chat.id, '❌ ДЗ с таким номером не найдено.')
            return

        date, photo_paths_str, comment = homework
        photo_paths = photo_paths_str.split(',')

        media = []
        for i, photo_path in enumerate(photo_paths):
            with open(photo_path, 'rb') as photo_file:
                photo_data = photo_file.read()

            if i == 0:
                caption = f'📅 Дата: {date}'
                if comment:
                    caption += f'\n💬 Комментарий: {comment}'
                caption += f'\n📷 Всего фото: {len(photo_paths)}'
                media.append(types.InputMediaPhoto(photo_data, caption=caption))
            else:
                media.append(types.InputMediaPhoto(photo_data))

        bot.send_media_group(message.chat.id, media)

    except ValueError:
        bot.send_message(message.chat.id, '❌ Неверный номер ДЗ. Используйте номер из списка /list_hw')
    except Exception as e:
        bot.send_message(message.chat.id, f'❌ Ошибка: {str(e)}')


@bot.message_handler(commands=['hws'])
def show_homeworks_menu(message):
    conn = sqlite3.connect('homework.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, date FROM homework WHERE visible = 1 ORDER BY date')
    homeworks = cursor.fetchall()
    conn.close()

    if not homeworks:
        bot.send_message(message.chat.id, '📭 Нет активных домашних заданий.')
        return

    markup = types.InlineKeyboardMarkup(row_width=2)

    buttons = []
    for hw_id, date in homeworks:
        button = types.InlineKeyboardButton(f'📅 {date}', callback_data=f'hw_{hw_id}')
        buttons.append(button)

    for i in range(0, len(buttons), 2):
        if i + 1 < len(buttons):
            markup.add(buttons[i], buttons[i + 1])
        else:
            markup.add(buttons[i])

    bot.send_message(message.chat.id,
                     '📚 Выберите домашнее задание по дате:',
                     reply_markup=markup)

def save_complete_homework(chat_id, comment):
    current_data = hw_data[chat_id]

    try:
        if not os.path.exists('homework_photos'):
            os.makedirs('homework_photos')

        photo_paths = []

        for i, photo_id in enumerate(current_data['photos']):
            file_info = bot.get_file(photo_id)
            downloaded_file = bot.download_file(file_info.file_path)

            file_extension = file_info.file_path.split('.')[-1]
            filename = f"{current_data['date']}_{chat_id}_{i}_{datetime.now().strftime('%H%M%S')}.{file_extension}"
            filepath = os.path.join('homework_photos', filename)

            with open(filepath, 'wb') as new_file:
                new_file.write(downloaded_file)
            photo_paths.append(filepath)

        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO homework (date, photo_paths, comment, visible)
            VALUES (?, ?, ?, ?)
        ''', (current_data['date'], ','.join(photo_paths), comment, 1))
        conn.commit()
        conn.close()

        response = (f'✅ Домашнее задание успешно сохранено!\n\n'
                    f'📅 Дата: {current_data["date"]}\n'
                    f'📷 Фото: {len(current_data["photos"])} шт.\n'
                    f'💬 Комментарий2: {comment if comment else "отсутствует"}')

        bot.send_message(chat_id, response)

        if photo_paths:
            media = []
            for i, photo_path in enumerate(photo_paths):
                with open(photo_path, 'rb') as photo_file:
                    photo_data = photo_file.read()

                if i == 0:
                    caption = f"📅 {current_data['date']}"
                    if comment:
                        caption += f"\n💬 {comment}"
                    media.append(types.InputMediaPhoto(photo_data, caption=caption))
                else:
                    media.append(types.InputMediaPhoto(photo_data))

            bot.send_media_group(chat_id, media)

    except Exception as e:
        bot.send_message(chat_id, f'❌ Произошла ошибка при сохранении: {str(e)}')

    if chat_id in hw_data:
        del hw_data[chat_id]

@bot.callback_query_handler(func=lambda call: call.data.startswith('hw_'))
def handle_homework_selection(call):
    hw_id = int(call.data[3:])

    try:
        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('SELECT date, photo_paths, comment FROM homework WHERE id = ?', (hw_id,))
        homework = cursor.fetchone()
        conn.close()

        if not homework:
            bot.answer_callback_query(call.id, '❌ ДЗ не найдено!')
            return

        date, photo_paths_str, comment = homework
        photo_paths = photo_paths_str.split(',')

        media = []
        for i, photo_path in enumerate(photo_paths):
            with open(photo_path, 'rb') as photo_file:
                photo_data = photo_file.read()

            if i == 0:
                caption = f'📅 Дата: {date}'
                if comment:
                    caption += f'\n💬 {comment}'
                media.append(types.InputMediaPhoto(photo_data, caption=caption))
            else:
                media.append(types.InputMediaPhoto(photo_data))

        bot.send_media_group(call.message.chat.id, media)

        bot.answer_callback_query(call.id, '✅ ДЗ загружено!')

    except Exception as e:
        bot.answer_callback_query(call.id, f'❌ Ошибка: {str(e)}')


@bot.message_handler(commands=['cleanup'])
def manual_cleanup(message):
    if str(message.from_user.id) in ALLOWED_IDS:
        cleanup_old_homeworks()
        bot.send_message(message.chat.id, '✅ Ручная очистка выполнена!')
    else:
        bot.send_message(message.chat.id, '❌ У вас нет прав для этой команды.')


@bot.message_handler(content_types=['text', 'photo'])
def handle_hw_process(message):
    chat_id = message.chat.id

    if message.content_type == 'text' and message.text.startswith('/'):
        return

    if chat_id not in hw_data:
        return

    current_data = hw_data[chat_id]
    current_step = current_data['step']

    if current_step == 'waiting_date' and message.content_type == 'text':
        try:
            date_obj = datetime.datetime.strptime(message.text, '%d.%m.%Y')
            today = datetime.datetime.now().date()

            if date_obj.date() < today:
                bot.send_message(chat_id,
                                 '❌ Нельзя ввести дату раньше сегодняшней! Пожалуйста, введите корректную дату (в формате ДД.ММ.ГГГГ):')
                return

            current_data['date'] = message.text
            current_data['step'] = 'waiting_photos'

            markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
            btn_done = types.KeyboardButton('✅ Завершить добавление фото')
            markup.add(btn_done)

            bot.send_message(chat_id,
                             '✅ Дата сохранена!\n\n'
                             '📷 Шаг 2/3: Теперь отправьте фото с домашним заданием.\n'
                             'Можно отправить несколько фото.\n'
                             'После отправки всех фото нажмите "✅ Завершить добавление фото"',
                             reply_markup=markup)
        except ValueError:
            bot.send_message(chat_id,
                             '❌ Неверный формат даты! Пожалуйста, введите дату в формате ДД.ММ.ГГГГ (например, 25.12.2024):')

    elif current_step == 'waiting_photos' and message.content_type == 'photo':
        file_id = message.photo[-1].file_id
        current_data['photos'].append(file_id)
        bot.send_message(chat_id, f'✅ Фото добавлено! Всего фото: {len(current_data["photos"])}')

    elif current_step == 'waiting_photos' and message.text == '✅ Завершить добавление фото':
        if not current_data['photos']:
            bot.send_message(chat_id, '❌ Вы не отправили ни одного фото! Процесс отменен.',
                             reply_markup=types.ReplyKeyboardRemove())
            del hw_data[chat_id]
            return

        current_data['step'] = 'waiting_comment_choice'

        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
        btn_yes = types.KeyboardButton('✅ Да')
        btn_no = types.KeyboardButton('❌ Нет')
        markup.add(btn_yes, btn_no)

        bot.send_message(chat_id,
                         f'✅ Добавлено фото: {len(current_data["photos"])} шт.\n\n'
                         '💬 Шаг 3/3: Хотите добавить комментарий к домашнему заданию?',
                         reply_markup=markup)

    elif current_step == 'waiting_comment_choice' and message.content_type == 'text':
        if message.text == '✅ Да':
            current_data['step'] = 'waiting_comment_text'
            bot.send_message(chat_id,
                             '📝 Введите комментарий к домашнему заданию:',
                             reply_markup=types.ReplyKeyboardRemove())

        elif message.text == '❌ Нет':
            save_complete_homework(chat_id, '')

    elif current_step == 'waiting_comment_text' and message.content_type == 'text':
        save_complete_homework(chat_id, message.text)


def save_complete_homework(chat_id, comment):
    current_data = hw_data[chat_id]

    try:
        if not os.path.exists('homework_photos'):
            os.makedirs('homework_photos')

        photo_paths = []

        for i, photo_id in enumerate(current_data['photos']):
            file_info = bot.get_file(photo_id)
            downloaded_file = bot.download_file(file_info.file_path)

            file_extension = file_info.file_path.split('.')[-1]
            filename = f"{current_data['date']}_{chat_id}_{i}_{datetime.datetime.now().strftime('%H%M%S')}.{file_extension}"
            filepath = os.path.join('homework_photos', filename)

            with open(filepath, 'wb') as new_file:
                new_file.write(downloaded_file)
            photo_paths.append(filepath)

        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO homework (date, photo_paths, comment)
            VALUES (?, ?, ?)
        ''', (current_data['date'], ','.join(photo_paths), comment))
        conn.commit()
        conn.close()

        response = (f'✅ Домашнее задание успешно сохранено!\n\n'
                    f'📅 Дата: {current_data["date"]}\n'
                    f'📷 Фото: {len(current_data["photos"])} шт.\n'
                    f'💬 Комментарий {comment if comment else "отсутствует"}')

        bot.send_message(chat_id, response)

        if photo_paths:
            media = []
            for i, photo_path in enumerate(photo_paths):
                with open(photo_path, 'rb') as photo_file:
                    photo_data = photo_file.read()

                if i == 0:
                    caption = f"📅 {current_data['date']}"
                    if comment:
                        caption += f"\n💬 {comment}"
                    media.append(types.InputMediaPhoto(photo_data, caption=caption))
                else:
                    media.append(types.InputMediaPhoto(photo_data))

            bot.send_media_group(chat_id, media)

    except Exception as e:
        bot.send_message(chat_id, f'❌ Произошла ошибка при сохранении: {str(e)}')

    if chat_id in hw_data:
        del hw_data[chat_id]


@bot.message_handler(commands=['start'], chat_types=['group', 'supergroup'])
def start_group(message):
    bot.send_message(message.chat.id, 'Данный бот создан специально для рассылки внутри класса.')

@bot.message_handler(commands=['hws'], chat_types=['group', 'supergroup'])
def show_homeworks_menu_group(message):
    conn = sqlite3.connect('homework.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, date FROM homework WHERE visible = 1 ORDER BY date')
    homeworks = cursor.fetchall()
    conn.close()

    if not homeworks:
        bot.send_message(message.chat.id, '📭 Нет активных домашних заданий.')
        return

    markup = types.InlineKeyboardMarkup(row_width=2)

    buttons = []
    for hw_id, date in homeworks:
        button = types.InlineKeyboardButton(f'📅 {date}', callback_data=f'hw_{hw_id}')
        buttons.append(button)

    for i in range(0, len(buttons), 2):
        if i + 1 < len(buttons):
            markup.add(buttons[i], buttons[i + 1])
        else:
            markup.add(buttons[i])

    bot.send_message(message.chat.id,
                     '📚 Выберите домашнее задание по дате:',
                     reply_markup=markup)

@bot.message_handler(commands=['list_hw'], chat_types=['group', 'supergroup'])
def list_homework_group(message):
    conn = sqlite3.connect('homework.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, date, comment, photo_paths FROM homework ORDER BY date')
    homeworks = cursor.fetchall()
    conn.close()

    if not homeworks:
        bot.send_message(message.chat.id, '📭 Нет сохраненных домашних заданий.')
        return

    response = '📚 Список домашних заданий:\n\n'
    for hw in homeworks:
        photo_count = len(hw[3].split(',')) if hw[3] else 0
        response += f'#{hw[0]} 📅 {hw[1]}\n'
        response += f'   📷 Фото: {photo_count} шт.\n'
        if hw[2]:
            response += f'   💬 {hw[2]}\n'
        response += '─' * 20 + '\n'

    bot.send_message(message.chat.id, response)

@bot.message_handler(commands=['show_hw'], chat_types=['group', 'supergroup'])
def show_homework_group(message):
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.send_message(message.chat.id, 'Использование: /show_hw <номер>')
            return

        hw_id = int(parts[1])

        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('SELECT date, photo_paths, comment FROM homework WHERE id = ?', (hw_id,))
        homework = cursor.fetchone()
        conn.close()

        if not homework:
            bot.send_message(message.chat.id, '❌ ДЗ с таким номером не найдено.')
            return

        date, photo_paths_str, comment = homework
        photo_paths = photo_paths_str.split(',')

        media = []
        for i, photo_path in enumerate(photo_paths):
            with open(photo_path, 'rb') as photo_file:
                photo_data = photo_file.read()

            if i == 0:
                caption = f'📅 Дата: {date}'
                if comment:
                    caption += f'\n💬 Комментарий: {comment}'
                caption += f'\n📷 Всего фото: {len(photo_paths)}'
                media.append(types.InputMediaPhoto(photo_data, caption=caption))
            else:
                media.append(types.InputMediaPhoto(photo_data))

        bot.send_media_group(message.chat.id, media)

    except ValueError:
        bot.send_message(message.chat.id, '❌ Неверный номер ДЗ. Используйте номер из списка /list_hw')
    except Exception as e:
        bot.send_message(message.chat.id, f'❌ Ошибка: {str(e)}')

def save_complete_homework(chat_id, comment):
    current_data = hw_data[chat_id]

    try:
        if not os.path.exists('homework_photos'):
            os.makedirs('homework_photos')

        photo_paths = []

        for i, photo_id in enumerate(current_data['photos']):
            file_info = bot.get_file(photo_id)
            downloaded_file = bot.download_file(file_info.file_path)

            file_extension = file_info.file_path.split('.')[-1]
            filename = f"{current_data['date']}_{chat_id}_{i}_{datetime.datetime.now().strftime('%H%M%S')}.{file_extension}"
            filepath = os.path.join('homework_photos', filename)

            with open(filepath, 'wb') as new_file:
                new_file.write(downloaded_file)
            photo_paths.append(filepath)

        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO homework (date, photo_paths, comment, visible)
            VALUES (?, ?, ?, ?)
        ''', (current_data['date'], ','.join(photo_paths), comment, 1))
        conn.commit()
        conn.close()

        response = (f'✅ Домашнее задание успешно сохранено!\n\n'
                    f'📅 Дата: {current_data["date"]}\n'
                    f'📷 Фото: {len(current_data["photos"])} шт.\n'
                    f'💬 Комментарий: {comment if comment else "отсутствует"}')

        bot.send_message(chat_id, response)

        if photo_paths:
            media = []
            for i, photo_path in enumerate(photo_paths):
                with open(photo_path, 'rb') as photo_file:
                    photo_data = photo_file.read()

                if i == 0:
                    caption = f"📅 {current_data['date']}"
                    if comment:
                        caption += f"\n💬 {comment}"
                    media.append(types.InputMediaPhoto(photo_data, caption=caption))
                else:
                    media.append(types.InputMediaPhoto(photo_data))

            bot.send_media_group(chat_id, media)

    except Exception as e:
        bot.send_message(chat_id, f'❌ Произошла ошибка при сохранении: {str(e)}')

    if chat_id in hw_data:
        del hw_data[chat_id]

@bot.callback_query_handler(func=lambda call: call.data.startswith('hw_'))
def handle_homework_selection(call):
    hw_id = int(call.data[3:])

    try:
        conn = sqlite3.connect('homework.db')
        cursor = conn.cursor()
        cursor.execute('SELECT date, photo_paths, comment FROM homework WHERE id = ?', (hw_id,))
        homework = cursor.fetchone()
        conn.close()

        if not homework:
            bot.answer_callback_query(call.id, '❌ ДЗ не найдено!')
            return

        date, photo_paths_str, comment = homework
        photo_paths = photo_paths_str.split(',')

        media = []
        for i, photo_path in enumerate(photo_paths):
            with open(photo_path, 'rb') as photo_file:
                photo_data = photo_file.read()

            if i == 0:
                caption = f'📅 Дата: {date}'
                if comment:
                    caption += f'\n💬 Комментарий: {comment}'
                media.append(types.InputMediaPhoto(photo_data, caption=caption))
            else:
                media.append(types.InputMediaPhoto(photo_data))

        bot.send_media_group(call.message.chat.id, media)
        bot.answer_callback_query(call.id, '✅ ДЗ загружено!')

    except Exception as e:
        bot.answer_callback_query(call.id, f'❌ Ошибка: {str(e)}')

@bot.message_handler(content_types=['text', 'photo'])
def handle_hw_process(message):
    chat_id = message.chat.id

    if message.content_type == 'text' and message.text.startswith('/'):
        return

    if chat_id not in hw_data:
        return

    current_data = hw_data[chat_id]
    current_step = current_data['step']

    if current_step == 'waiting_date' and message.content_type == 'text':
        try:
            date_obj = datetime.datetime.strptime(message.text, '%d.%m.%Y')
            today = datetime.datetime.now().date()

            if date_obj.date() < today:
                bot.send_message(chat_id,
                                 '❌ Нельзя ввести дату раньше сегодняшней! Пожалуйста, введите корректную дату (в формате ДД.ММ.ГГГГ):')
                return

            current_data['date'] = message.text
            current_data['step'] = 'waiting_photos'

            markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
            btn_done = types.KeyboardButton('✅ Завершить добавление фото')
            markup.add(btn_done)

            bot.send_message(chat_id,
                             '✅ Дата сохранена!\n\n'
                             '📷 Шаг 2/3: Теперь отправьте фото с домашним заданием.\n'
                             'Можно отправить несколько фото.\n'
                             'После отправки всех фото нажмите "✅ Завершить добавление фото"',
                             reply_markup=markup)
        except ValueError:
            bot.send_message(chat_id,
                             '❌ Неверный формат даты! Пожалуйста, введите дату в формате ДД.ММ.ГГГГ (например, 25.12.2024):')

    elif current_step == 'waiting_photos' and message.content_type == 'photo':
        file_id = message.photo[-1].file_id
        current_data['photos'].append(file_id)
        bot.send_message(chat_id, f'✅ Фото добавлено! Всего фото: {len(current_data["photos"])}')

    elif current_step == 'waiting_photos' and message.text == '✅ Завершить добавление фото':
        if not current_data['photos']:
            bot.send_message(chat_id, '❌ Вы не отправили ни одного фото! Процесс отменен.',
                             reply_markup=types.ReplyKeyboardRemove())
            del hw_data[chat_id]
            return

        current_data['step'] = 'waiting_comment_choice'

        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
        btn_yes = types.KeyboardButton('✅ Да')
        btn_no = types.KeyboardButton('❌ Нет')
        markup.add(btn_yes, btn_no)

        bot.send_message(chat_id,
                         f'✅ Добавлено фото: {len(current_data["photos"])} шт.\n\n'
                         '💬 Шаг 3/3: Хотите добавить комментарий к домашнему заданию?',
                         reply_markup=markup)

    elif current_step == 'waiting_comment_choice' and message.content_type == 'text':
        if message.text == '✅ Да':
            current_data['step'] = 'waiting_comment_text'
            bot.send_message(chat_id,
                             '📝 Введите комментарий к домашнему заданию:',
                             reply_markup=types.ReplyKeyboardRemove())

        elif message.text == '❌ Нет':
            save_complete_homework(chat_id, '')

    elif current_step == 'waiting_comment_text' and message.content_type == 'text':
        save_complete_homework(chat_id, message.text)








bot.polling(none_stop=True)