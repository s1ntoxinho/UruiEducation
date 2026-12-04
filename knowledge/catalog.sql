PRAGMA foreign_keys = ON;

CREATE TABLE sources (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    publisher TEXT NOT NULL,
    url TEXT NOT NULL CHECK (url LIKE 'https://%'),
    use_as TEXT NOT NULL CHECK (use_as IN ('curriculum', 'calendar', 'school', 'preparation', 'lesson', 'guidance')),
    official INTEGER NOT NULL CHECK (official IN (0, 1)),
    notes TEXT NOT NULL
);

CREATE TABLE curriculum_subjects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    first_grade INTEGER NOT NULL CHECK (first_grade BETWEEN 1 AND 11),
    last_grade INTEGER NOT NULL CHECK (last_grade BETWEEN first_grade AND 11),
    category TEXT NOT NULL CHECK (category IN ('subject', 'course', 'module', 'option')),
    parent_name TEXT,
    source_url TEXT NOT NULL CHECK (source_url LIKE 'https://%'),
    note TEXT NOT NULL DEFAULT ''
);

CREATE VIEW curriculum_by_grade AS
WITH RECURSIVE grades(grade) AS (
    VALUES (1) UNION ALL SELECT grade + 1 FROM grades WHERE grade < 11
)
SELECT grades.grade, s.id, s.name, s.category, s.parent_name, s.source_url, s.note
FROM grades JOIN curriculum_subjects AS s ON grades.grade BETWEEN s.first_grade AND s.last_grade;

CREATE TABLE topics (
    id TEXT PRIMARY KEY,
    grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 11),
    subject TEXT NOT NULL,
    name TEXT NOT NULL,
    explanation TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(id),
    source_page INTEGER NOT NULL CHECK (source_page > 0),
    UNIQUE (grade, subject, name)
);

CREATE TABLE exercises (
    id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL REFERENCES topics(id),
    kind TEXT NOT NULL CHECK (kind IN ('practice', 'retry')),
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    hint TEXT NOT NULL,
    common_error TEXT
);

CREATE TABLE assessment_dates (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('ВПР', 'ОГЭ', 'ЕГЭ')),
    year INTEGER NOT NULL,
    grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 11),
    starts_on TEXT,
    ends_on TEXT,
    status TEXT NOT NULL CHECK (status IN ('confirmed', 'draft')),
    source_id TEXT NOT NULL REFERENCES sources(id),
    checked_on TEXT NOT NULL,
    scope TEXT NOT NULL,
    notes TEXT NOT NULL,
    subject TEXT,
    phase TEXT,
    CHECK (
        (starts_on IS NOT NULL AND ends_on IS NOT NULL AND starts_on <= ends_on)
        OR (starts_on IS NULL AND ends_on IS NULL AND status = 'draft')
    )
);

CREATE TABLE preparation_links (
    kind TEXT NOT NULL CHECK (kind IN ('ВПР', 'ОГЭ', 'ЕГЭ')),
    source_id TEXT NOT NULL REFERENCES sources(id),
    priority INTEGER NOT NULL CHECK (priority > 0),
    PRIMARY KEY (kind, source_id)
);

CREATE TABLE backlog (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('planned', 'prototype')),
    acceptance TEXT NOT NULL
);

CREATE TABLE dialogue_examples (
    id TEXT PRIMARY KEY,
    situation TEXT NOT NULL,
    reply TEXT NOT NULL
);

CREATE TABLE dialogue_styles (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    instruction TEXT NOT NULL
);

CREATE VIEW study_cards AS
SELECT t.id, t.grade, t.subject, t.name, t.explanation,
       s.title AS source_title, s.url || '#page=' || t.source_page AS source_url
FROM topics AS t JOIN sources AS s ON s.id = t.source_id;

CREATE VIEW confirmed_assessments AS
SELECT d.*, s.title AS source_title, s.url AS source_url
FROM assessment_dates AS d JOIN sources AS s ON s.id = d.source_id
WHERE d.status = 'confirmed' AND s.official = 1 AND s.use_as = 'calendar';

CREATE VIEW exam_preparation AS
SELECT p.kind, p.priority, s.title, s.url, s.official, s.notes
FROM preparation_links AS p JOIN sources AS s ON s.id = p.source_id;

INSERT INTO sources VALUES
    ('edsoo', 'Федеральные рабочие программы', 'ЕДСОО', 'https://edsoo.ru/rabochie-programmy/', 'curriculum', 1, 'Каталог программ по предметам, ступеням и уровням.'),
    ('math-1-4', 'ФРП по математике, 1–4 классы', 'ЕДСОО', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_matematika_1-4.pdf', 'curriculum', 1, 'Опубликованная версия 2025 года.'),
    ('math-5-9', 'ФРП по математике, 5–9 классы, базовый уровень', 'ЕДСОО', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_ooo_frp_matematika-5-9_baza.pdf', 'curriculum', 1, 'Опубликованная версия 2025 года.'),
    ('math-10-11', 'ФРП по математике, 10–11 классы, базовый уровень', 'ЕДСОО', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_soo_frp_matematika_10_11_baz.pdf', 'curriculum', 1, 'Опубликованная версия 2025 года.'),
    ('resh', 'Российская электронная школа', 'Минпросвещения России', 'https://resh.edu.ru/', 'lesson', 1, 'Ссылки на уроки, упражнения и контрольные задания. Для импорта контента нужна отдельная проверка условий.'),
    ('my-school', 'Универсальная библиотека ЦОК «Моя школа»', 'Госуслуги', 'https://www.gosuslugi.ru/landing/edu-content', 'lesson', 1, 'Каталог уроков и интерактивных заданий. Для части материалов требуется вход.'),
    ('vpr-order-901', 'Приказ Рособрнадзора от 28.04.2026 № 901', 'Рособрнадзор', 'https://sysert.uoedu.ru/file/download?id=2157', 'calendar', 1, 'Подписанный приказ, опубликованный управлением образования Сысертского муниципального округа. Устанавливает федеральные окна ВПР.'),
    ('gia-2027-drafts', 'Проекты расписаний ЕГЭ и ОГЭ на 2027 год', 'Минпросвещения России', 'https://edu.gov.ru/press/12259/sergey-kravcov-proekty-grafika-provedeniya-ekzamenov-pozvolyayut-uchenikam-spokoyno-i-kachestvenno-podgotovitsya-k-nim', 'calendar', 1, 'Публикация от 26.10.2026 сообщает о проектах приказов.'),
    ('gia-navigator', 'Навигатор ГИА', 'Рособрнадзор', 'https://obrnadzor.gov.ru/navigator-gia/', 'calendar', 1, 'Источник федерального расписания для дальнейшей проверки.'),
    ('legal-publication', 'Официальное опубликование правовых актов', 'Государственная система правовой информации', 'https://publication.pravo.gov.ru/', 'calendar', 1, 'Поиск опубликованных приказов и изменений к ним.'),
    ('sgo-yakutsk', 'Сетевой город. Образование, Якутия', 'Управление образования Якутска', 'https://sgo.e-yakutia.ru/', 'school', 1, 'Личный школьный график при наличии записи и разрешённого доступа.'),
    ('sgo-api', 'Программный интерфейс «Сетевого города»', 'ИРТех', 'https://www.ir-tech.ru/?products=integrirovannye-produkty', 'school', 1, 'Интерфейс для данных личного дневника разработчик предоставляет по запросу. Доступ и наличие нужных событий в Якутии предстоит подтвердить.'),
    ('fioco-vpr', 'ФИОКО — образцы и описания ВПР', 'ФИОКО', 'https://fioco.ru/nav-vpr-oo', 'preparation', 1, 'Образцы работ и материалы по ВПР.'),
    ('fipi-oge-demo', 'ФИПИ — демоверсии ОГЭ', 'ФИПИ', 'https://fipi.ru/oge/demoversii-specifikacii-kodifikatory', 'preparation', 1, 'Проверять учебный год и предмет перед рекомендацией.'),
    ('fipi-ege-demo', 'ФИПИ — демоверсии ЕГЭ', 'ФИПИ', 'https://fipi.ru/ege/demoversii-specifikacii-kodifikatory', 'preparation', 1, 'Проверять учебный год, предмет и уровень математики.'),
    ('fipi-oge-bank', 'ФИПИ — открытый банк ОГЭ', 'ФИПИ', 'https://fipi.ru/oge/otkrytyy-bank-zadaniy-oge', 'preparation', 1, 'Официальный банк заданий.'),
    ('fipi-ege-bank', 'ФИПИ — открытый банк ЕГЭ', 'ФИПИ', 'https://fipi.ru/ege/otkrytyy-bank-zadaniy-ege', 'preparation', 1, 'Официальный банк заданий.'),
    ('fipi-oge-nav', 'ФИПИ — навигатор подготовки к ОГЭ', 'ФИПИ', 'https://fipi.ru/navigator-podgotovki/navigator-oge', 'preparation', 1, 'Рекомендации по предметам.'),
    ('fipi-ege-nav', 'ФИПИ — навигатор подготовки к ЕГЭ', 'ФИПИ', 'https://fipi.ru/navigator-podgotovki/navigator-ege', 'preparation', 1, 'Рекомендации по предметам.'),
    ('sdamgia-vpr', 'Сдам ГИА — Решу ВПР', 'Сдам ГИА', 'https://vpr.sdamgia.ru/', 'preparation', 0, 'Дополнительные тренировки.'),
    ('sdamgia-oge', 'Сдам ГИА — Решу ОГЭ', 'Сдам ГИА', 'https://oge.sdamgia.ru/', 'preparation', 0, 'Дополнительные тренировки.'),
    ('sdamgia-ege', 'Сдам ГИА — Решу ЕГЭ', 'Сдам ГИА', 'https://ege.sdamgia.ru/', 'preparation', 0, 'Дополнительные тренировки.'),
    ('bvb', 'Россия — мои горизонты', 'Билет в будущее', 'https://kb.bvbinfo.ru/', 'guidance', 1, 'Примеры профориентационных занятий и профессиональных проб для 6–11 классов.');

-- Объяснения и упражнения написаны для Уруя. Программы служат источниками привязки к классу.
INSERT INTO curriculum_subjects (id, name, first_grade, last_grade, category, parent_name, source_url, note) VALUES
    ('russian', 'Русский язык', 1, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('reading', 'Литературное чтение', 1, 4, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('literature', 'Литература', 5, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'В 10–11-х классах предусмотрены базовый и углублённый уровни.'),
    ('foreign', 'Иностранный язык', 2, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'В реестре есть программы английского, немецкого, французского, испанского и китайского языков. Язык определяется учебным планом школы.'),
    ('world', 'Окружающий мир', 1, 4, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('math', 'Математика', 1, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'С 7-го класса состоит из нескольких учебных курсов. На старших ступенях есть базовые и углублённые программы.'),
    ('algebra', 'Алгебра', 7, 9, 'course', 'Математика', 'https://edsoo.ru/wp-content/uploads/2025/06/05_frp_matematika-5-9-klassy_baza_17062025_itog-na-sajt.pdf', ''),
    ('analysis', 'Алгебра и начала математического анализа', 10, 11, 'course', 'Математика', 'https://edsoo.ru/wp-content/uploads/2025/06/21_frp_matematika_10_11-klassy_baza_04062025_itog-na-sajt.pdf', ''),
    ('geometry', 'Геометрия', 7, 11, 'course', 'Математика', 'https://edsoo.ru/rabochie-programmy/', ''),
    ('probability', 'Вероятность и статистика', 7, 11, 'course', 'Математика', 'https://edsoo.ru/rabochie-programmy/', ''),
    ('informatics', 'Информатика', 7, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'Базовый или углублённый уровень.'),
    ('physics', 'Физика', 7, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'Базовый или углублённый уровень. В старшей школе темы астрономии входят в программу физики.'),
    ('chemistry', 'Химия', 8, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'Базовый или углублённый уровень.'),
    ('biology', 'Биология', 5, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'Базовый или углублённый уровень.'),
    ('geography', 'География', 5, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'В 10–11-х классах предусмотрены базовый и углублённый уровни.'),
    ('history', 'История', 5, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', 'В 10–11-х классах предусмотрены базовый и углублённый уровни.'),
    ('history-russia', 'История России', 6, 11, 'course', 'История', 'https://edsoo.ru/2025/02/17/izmeneniya-v-federalnye-osnovnye-obshheobrazovatelnye-programmy/', ''),
    ('world-history', 'Всеобщая история', 5, 11, 'course', 'История', 'https://edsoo.ru/rabochie-programmy/', 'В 5-м классе — история Древнего мира.'),
    ('local-history', 'История нашего края', 5, 7, 'course', 'История', 'https://edsoo.ru/2025/02/17/izmeneniya-v-federalnye-osnovnye-obshheobrazovatelnye-programmy/', 'Содержание зависит от региона.'),
    ('recent-history', 'Введение в новейшую историю России', 9, 9, 'module', 'История', 'https://edsoo.ru/otvety-na-chasto-zadavaemye-voprosy/', ''),
    ('social-studies', 'Обществознание', 9, 11, 'subject', NULL, 'https://edsoo.ru/wp-content/uploads/2026/08/obshhestvoznanie.pdf', 'Распределение на 2026/27 учебный год.'),
    ('religious-ethics', 'Основы религиозных культур и светской этики', 4, 4, 'subject', NULL, 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Выбирается один из шести модулей ОРКСЭ.'),
    ('orthodox', 'Основы православной культуры', 4, 4, 'module', 'ОРКСЭ', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Модуль по выбору.'),
    ('islamic', 'Основы исламской культуры', 4, 4, 'module', 'ОРКСЭ', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Модуль по выбору.'),
    ('buddhist', 'Основы буддийской культуры', 4, 4, 'module', 'ОРКСЭ', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Модуль по выбору.'),
    ('jewish', 'Основы иудейской культуры', 4, 4, 'module', 'ОРКСЭ', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Модуль по выбору.'),
    ('religious-cultures', 'Основы религиозных культур народов России', 4, 4, 'module', 'ОРКСЭ', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Модуль по выбору.'),
    ('secular-ethics', 'Основы светской этики', 4, 4, 'module', 'ОРКСЭ', 'https://edsoo.ru/wp-content/uploads/2025/07/2025_noo_frp_orkse_4.pdf', 'Модуль по выбору.'),
    ('dnkr-5', 'Духовно-нравственная культура России', 5, 5, 'subject', NULL, 'https://edu.gov.ru/press/11456/sergey-kravcov-predmet-dnkr-osnovan-na-izuchenii-tradicionnyh-cennostey-s-oporoy-na-utverzhdennyy-na-federalnom-urovne-panteon-geroev/', 'Поэтапный запуск со второго полугодия 2026/27.'),
    ('dnkr-6-7', 'Духовно-нравственная культура России', 6, 7, 'subject', NULL, 'https://edu.gov.ru/press/11456/sergey-kravcov-predmet-dnkr-osnovan-na-izuchenii-tradicionnyh-cennostey-s-oporoy-na-utverzhdennyy-na-federalnom-urovne-panteon-geroev/', 'Поэтапный запуск с 2027/28.'),
    ('music', 'Музыка', 1, 8, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('art', 'Изобразительное искусство', 1, 7, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('technology', 'Труд (технология)', 1, 9, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('pe', 'Физическая культура', 1, 11, 'subject', NULL, 'https://edsoo.ru/rabochie-programmy/', ''),
    ('safety', 'Основы безопасности и защиты Родины', 8, 11, 'subject', NULL, 'https://edsoo.ru/mr-obzh/', 'ОБЗР.'),
    ('project', 'Индивидуальный проект', 10, 11, 'course', NULL, 'https://fgosreestr.edsoo.ru/educational-programs', 'Период выполнения устанавливает школа в рамках 10–11-х классов.'),
    ('native', 'Родной язык', 1, 11, 'option', NULL, 'https://fgosreestr.edsoo.ru/educational-programs', 'Конкретный язык и наличие предмета определяет учебный план школы.'),
    ('native-reading', 'Литературное чтение на родном языке', 1, 4, 'option', NULL, 'https://fgosreestr.edsoo.ru/educational-programs', 'Для вариантов учебного плана с изучением родного языка.'),
    ('native-literature', 'Родная литература', 5, 11, 'option', NULL, 'https://fgosreestr.edsoo.ru/educational-programs', 'Для вариантов учебного плана с изучением родного языка.'),
    ('second-foreign', 'Второй иностранный язык', 5, 11, 'option', NULL, 'https://fgosreestr.edsoo.ru/educational-programs', 'При наличии в учебном плане школы.');

INSERT INTO topics VALUES
    ('addition-to-20', 1, 'Математика', 'Сложение в пределах 20', 'Если одно из чисел близко к десяти, удобно сначала дополнить его до десяти. Затем прибавь то, что осталось.', 'math-1-4', 6),
    ('multiplication', 2, 'Математика', 'Табличное умножение', 'Умножение помогает посчитать одинаковые группы. Если в каждой из четырёх коробок по три карандаша, число 3 надо взять четыре раза.', 'math-1-4', 8),
    ('division-remainder', 3, 'Математика', 'Деление с остатком', 'При делении с остатком посчитай, сколько получается целых групп и сколько предметов остаётся. Остаток меньше числа предметов в одной группе.', 'math-1-4', 23),
    ('long-division-two-digits', 4, 'Математика', 'Письменное деление на двузначное число', 'При письменном делении подбирай цифры частного по очереди. Проверяй каждую цифру умножением на делитель.', 'math-1-4', 15),
    ('equal-denominator-fractions', 5, 'Математика', 'Сложение дробей с одинаковыми знаменателями', 'Знаменатель показывает, на сколько одинаковых долей разделено целое. При сложении долей одного размера складываем числители, а размер долей сохраняем.', 'math-5-9', 14),
    ('greatest-common-divisor', 6, 'Математика', 'Наибольший общий делитель', 'Это самое большое число, на которое оба числа делятся без остатка. Можно выписать делители обоих чисел и найти наибольшее совпадение.', 'math-5-9', 30),
    ('linear-equation', 7, 'Алгебра', 'Линейное уравнение с одной переменной', 'Представь уравнение как равновесие. Если вычесть одно и то же из обеих частей или разделить обе части на одно ненулевое число, равенство сохранится.', 'math-5-9', 42),
    ('quadratic-equation', 8, 'Алгебра', 'Квадратные уравнения', 'В квадратном уравнении старшая степень неизвестного равна двум. У простого уравнения x² = 9 два решения, поскольку и 3, и −3 при возведении в квадрат дают 9.', 'math-5-9', 43),
    ('arithmetic-progression', 9, 'Алгебра', 'Арифметическая прогрессия', 'В арифметической прогрессии каждый следующий член получается прибавлением одного и того же числа. Чтобы найти пятый член, нужно сделать четыре таких шага от первого.', 'math-5-9', 44),
    ('trig-identity', 10, 'Алгебра и начала анализа', 'Основное тригонометрическое тождество', 'На единичной окружности квадрат расстояния до центра равен единице. Поэтому квадрат синуса и квадрат косинуса одного угла в сумме дают 1.', 'math-10-11', 15),
    ('logarithm', 11, 'Алгебра и начала анализа', 'Логарифм числа', 'Логарифм отвечает на вопрос, в какую степень нужно возвести основание, чтобы получить заданное положительное число. Например, логарифм 25 по основанию 5 равен 2.', 'math-10-11', 16);

INSERT INTO exercises VALUES
    ('add-01', 'addition-to-20', 'practice', 'У Лены было 8 фишек. Ей дали ещё 5. Сколько фишек стало?', '13', 'Сколько нужно добавить к 8, чтобы получилось 10? Используй столько фишек из пяти, а затем прибавь остаток.', NULL),
    ('mult-01', 'multiplication', 'practice', 'В пяти пакетах лежит по четыре яблока. Сколько яблок во всех пакетах?', '20', 'Запиши число 4 столько раз, сколько пакетов, и сложи.', NULL),
    ('remainder-01', 'division-remainder', 'practice', 'Разложи 29 наклеек по 6 в конверт. Сколько полных конвертов получится и сколько наклеек останется?', '4 конверта, остаток 5', 'Найди ближайшее к 29 число из таблицы умножения на 6, которое не превышает 29.', NULL),
    ('division-01', 'long-division-two-digits', 'practice', 'Раздели 816 на 24.', '34', 'Начни с первых двух цифр делимого. Найди, сколько раз 24 помещается в 81.', NULL),
    ('fractions-01', 'equal-denominator-fractions', 'practice', 'Вычисли 2/9 + 4/9. Ответ можно сократить.', '2/3', 'Каждая доля имеет размер 1/9. Посчитай, сколько таких долей получается.', 'Складывает знаменатели вместе с числителями.'),
    ('fractions-retry-01', 'equal-denominator-fractions', 'retry', 'На одной тарелке 1/8 пирога, на другой 3/8 такого же пирога. Какая часть одного пирога на двух тарелках?', '1/2', 'Посчитай восьмые доли. Затем проверь, можно ли упростить дробь.', 'Складывает знаменатели вместе с числителями.'),
    ('gcd-01', 'greatest-common-divisor', 'practice', 'Найди наибольший общий делитель 18 и 30.', '6', 'Выпиши делители 18 и отметь те, на которые делится 30.', NULL),
    ('linear-01', 'linear-equation', 'practice', 'Найди x в уравнении 4x + 7 = 31.', '6', 'Начни с вычитания 7 из обеих частей.', NULL),
    ('quadratic-01', 'quadratic-equation', 'practice', 'Найди все действительные решения уравнения x² = 49.', '−7 и 7', 'Проверь, каким будет квадрат положительного числа и противоположного ему отрицательного.', 'Проверяет только положительное решение.'),
    ('progression-01', 'arithmetic-progression', 'practice', 'Первый член прогрессии равен 4, разность равна 3. Чему равен пятый член?', '16', 'От первого до пятого члена четыре шага.', NULL),
    ('trig-01', 'trig-identity', 'practice', 'Синус угла равен 3/5. Чему равен квадрат косинуса этого угла?', '16/25', 'Вычти квадрат синуса из единицы.', NULL),
    ('log-01', 'logarithm', 'practice', 'Чему равен логарифм 81 по основанию 3?', '4', 'Запиши вопрос как уравнение 3ˣ = 81.', NULL);

INSERT INTO assessment_dates (id, kind, year, grade, starts_on, ends_on, status, source_id, checked_on, scope, notes) VALUES
    ('vpr-2027-paper-4', 'ВПР', 2027, 4, '2027-04-19', '2027-05-21', 'confirmed', 'vpr-order-901', '2026-12-03', 'Федеральное окно, бумажный формат', 'День конкретной работы уточняется по графику школы. Приказ предусматривает исключения.'),
    ('vpr-2027-paper-5', 'ВПР', 2027, 5, '2027-04-19', '2027-05-21', 'confirmed', 'vpr-order-901', '2026-12-03', 'Федеральное окно, бумажный формат', 'День конкретной работы уточняется по графику школы. Приказ предусматривает исключения.'),
    ('vpr-2027-paper-6', 'ВПР', 2027, 6, '2027-04-19', '2027-05-21', 'confirmed', 'vpr-order-901', '2026-12-03', 'Федеральное окно, бумажный формат', 'День конкретной работы уточняется по графику школы. Приказ предусматривает исключения.'),
    ('vpr-2027-paper-7', 'ВПР', 2027, 7, '2027-04-19', '2027-05-21', 'confirmed', 'vpr-order-901', '2026-12-03', 'Федеральное окно, бумажный формат', 'День конкретной работы уточняется по графику школы. Приказ предусматривает исключения.'),
    ('vpr-2027-paper-8', 'ВПР', 2027, 8, '2027-04-19', '2027-05-21', 'confirmed', 'vpr-order-901', '2026-12-03', 'Федеральное окно, бумажный формат', 'День конкретной работы уточняется по графику школы. Приказ предусматривает исключения.'),
    ('vpr-2027-paper-10', 'ВПР', 2027, 10, '2027-04-19', '2027-05-21', 'confirmed', 'vpr-order-901', '2026-12-03', 'Федеральное окно, бумажный формат', 'День конкретной работы уточняется по графику школы. Приказ предусматривает исключения.'),
    ('oge-2027-draft', 'ОГЭ', 2027, 9, NULL, NULL, 'draft', 'gia-2027-drafts', '2026-12-03', 'Федеральное расписание', 'Найден проект. Подтверждённые даты добавляются после проверки опубликованного приказа.'),
    ('ege-2027-draft', 'ЕГЭ', 2027, 11, NULL, NULL, 'draft', 'gia-2027-drafts', '2026-12-03', 'Федеральное расписание', 'Найден проект. Подтверждённые даты добавляются после проверки опубликованного приказа.');

INSERT INTO preparation_links VALUES
    ('ВПР', 'fioco-vpr', 1), ('ВПР', 'sdamgia-vpr', 2),
    ('ОГЭ', 'fipi-oge-demo', 1), ('ОГЭ', 'fipi-oge-bank', 2), ('ОГЭ', 'fipi-oge-nav', 3), ('ОГЭ', 'sdamgia-oge', 4),
    ('ЕГЭ', 'fipi-ege-demo', 1), ('ЕГЭ', 'fipi-ege-bank', 2), ('ЕГЭ', 'fipi-ege-nav', 3), ('ЕГЭ', 'sdamgia-ege', 4);

INSERT INTO backlog VALUES
    ('friendly-tone', 'Адаптация стиля общения', 'planned', 'Уруй предлагает выбрать краткий ответ, разбор по шагам или объяснение на примере. Учитывает явные пожелания школьника к обращению и темпу. Говорит тепло и уважительно. Представляется ИИ-помощником, избегает обещаний дружбы, поощрения секретности и давления.'),
    ('curriculum', 'База школьной программы', 'prototype', 'Для каждой карточки указаны класс, предмет, тема и страница программы. Ассистент сообщает класс по базе и предлагает познакомиться с темой раньше, если ребёнок хочет.'),
    ('mistakes', 'Работа над ошибками', 'planned', 'Уруй называет затруднение, даёт короткую подсказку и предлагает новый пример на тот же навык. Результат повторной попытки попадает в учебный отчёт.'),
    ('exam-watch', 'Актуализация дат проверочных работ и экзаменов', 'planned', 'Планировщик регулярно проверяет официальные публикации и сохраняет источник и дату проверки. Для ВПР различает федеральное окно и школьный день. ОГЭ и ЕГЭ фильтрует по предмету и периоду сдачи. Проекты помечает как проекты.'),
    ('school-calendar', 'Личный график из Сетевого города', 'planned', 'После подтверждения поддерживаемого доступа берёт школьную дату из дневника, если там есть запись. Если школьная дата неизвестна, показывает подтверждённое федеральное окно или предлагает указать дату вручную.'),
    ('exam-prep', 'Предложение подготовки к ближайшей работе', 'planned', 'Уруй учитывает подтверждённую дату, предмет и класс. В подходящем учебном разговоре предлагает одно короткое занятие и подходящую ссылку. Семья может настроить частоту и отключить проактивные предложения.'),
    ('guidance', 'Профориентация и учебное портфолио', 'planned', 'Ребёнок может пройти анкету и попробовать несколько коротких профпроб. История учебных навыков используется по выбору семьи и дополняет интересы, которые назвал сам школьник.');

INSERT INTO dialogue_examples VALUES
    ('advanced-quadratics', 'Семиклассник спрашивает о квадратных уравнениях.', 'Квадратные уравнения изучают в 8 классе. Можем посмотреть простую идею на примере `x² = 9`. Хочешь изучить эту тему?'),
    ('nearby-assessment', 'Известна школьная дата ВПР по математике, ребёнок повторяет дроби.', 'На следующей неделе у тебя ВПР по математике. Можем порешать пару задач на дроби. Хочешь начать с одной?');

INSERT INTO dialogue_styles VALUES
    ('brief', 'Коротко', 'Ответь простыми словами в нескольких предложениях. Предложи один следующий шаг.'),
    ('step-by-step', 'По шагам', 'Разбей объяснение на короткие шаги. Дай школьнику возможность самому выполнить следующий шаг.'),
    ('example', 'На примере', 'Начни с понятного похожего примера. Затем предложи ребёнку применить тот же принцип самостоятельно.');
