# RentSpace 1.0.1

Локальный учёт аренды одного торгового центра для Windows x64. Flask, Jinja2, SQLAlchemy Core через Session, PostgreSQL, Alembic. Интерфейс работает без внешних ресурсов. Все команды ниже выполняются в PowerShell из корня проекта.

![Обзор аренды](docs/screenshots/overview.png)

## Быстрый старт на Windows

Для первого запуска нужны Git, Windows Python 3.14 x64 с командой `py` и интернет. Скрипт установит зависимости в виртуальное окружение и скачает PostgreSQL 17.7 в папку проекта. Если вы уже распаковали ZIP, начните с третьей команды в папке с `setup.ps1`.

~~~powershell
git clone https://github.com/okinnajinn/rent-space.git
Set-Location rent-space
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Portable
.\.venv\Scripts\python.exe manage.py demo
.\.venv\Scripts\python.exe run.py
~~~

Оставьте терминал открытым. Для проверки паролей и запуска тестов используйте второе окно PowerShell из корня проекта. Если PostgreSQL уже установлен как служба, до выполнения команд выберите вариант подключения из раздела [Установка из чистой копии](#установка-из-чистой-копии).

## Вход на демонстрационный стенд

Файл с паролями создаётся локально при установке. Демоучётные записи появятся после команды `manage.py demo`.

Откройте http://127.0.0.1:5000. Чтобы узнать пароли, выполните локально следующую команду. Не включайте вывод в отчёт, переписку или скриншоты.

~~~powershell
Get-Content .env | Select-String '^(LANDLORD|MANAGER|ADMIN)_PASSWORD='
~~~

|Логин|Ключ начального пароля|Доступ|
|---|---|---|
|landlord|LANDLORD_PASSWORD|Арендодатель. Все реестры, задолженность и отчёты только для чтения|
|manager|MANAGER_PASSWORD|Также ведение справочников, договоров и расчётов|
|admin|ADMIN_PASSWORD|Дополнительно пользователи и журнал|

## Обновление существующей установки 1.0.0

Остановите Flask. Если используется переносной PostgreSQL, запустите его командой ` .\.venv\Scripts\python.exe manage.py start`. Сделайте резервную копию. В локальном файле `.env` переименуйте ключ `VIEWER_PASSWORD` в `LANDLORD_PASSWORD`, сохранив значение. Не копируйте поверх него шаблон. Закройте другие соединения, выполняющие запись.

~~~powershell
.\.venv\Scripts\python.exe manage.py backup
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe run.py
~~~

Ожидаемая ревизия — landlord. Миграция сохраняет идентификаторы и пароли. В базе с отметкой загрузки примера прежний логин viewer с ролью чтения станет landlord. Если новый логин уже занят, операция прерывается. Перед повтором разрешите конфликт в прежней версии через администратора, сохранив обе записи. Повторно загружать демоданные не требуется.

![Обзор арендодателя](docs/screenshots/landlord-overview.png)

## Установка из чистой копии

Понадобятся Windows Python 3.14 x64 с py и pip, PostgreSQL и браузер. Проверяйте Python через py, поскольку python в PATH может указывать на MSYS2. Для первой установки нужны интернет и свободное место под окружение и СУБД. Распакуйте ZIP в доступную для записи личную папку.

~~~powershell
py -0p
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Portable
.\.venv\Scripts\python.exe manage.py demo
.\.venv\Scripts\python.exe run.py
~~~

Вариант -Portable использует архив Windows x64 EDB, каталог .local и порт 55432. PostgreSQL запускается как пользовательский процесс. Служба Windows и автозагрузка не настраиваются. Существующий .env сохраняется. setup создаёт отдельные роли и БД rentspace и rentspace_test и применяет миграции. Не используйте занятые имена. Конфигурация приведена в .env.example. Переменные окружения приоритетны. Секреты генерируются локально. Ограничьте доступ других пользователей к .env, .local и backups. Загрузка demo создаёт начальные учётные записи и примеры один раз. После изменения пароля через интерфейс .env остаётся исходным.

Если уже есть отдельная локальная служба PostgreSQL с прослушиванием только loopback, вместо установки -Portable выполните следующую команду в чистой копии. Добавьте каталог bin PostgreSQL в PATH текущего терминала для резервирования. Потребуется пароль postgres.

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Port 5432
~~~

После этого выполните команды demo и run.py выше. Не смешивайте два способа установки в одной копии.

## Остановка и повторный запуск

Для обычного запуска нажмите Ctrl+C в терминале Flask. Для фонового запуска из среды разработки проверьте процесс на порту 5000. Следующий блок останавливает слушатель только при совпадении пути проекта и команды.

~~~powershell
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $proc | Select-Object ProcessId, ExecutablePath, CommandLine
    if ($proc.CommandLine -like "*$PWD*run.py*") { Stop-Process -Id $proc.ProcessId }
}
~~~

Для варианта -Portable остановите PostgreSQL после закрытия приложения и соединений. Для установленной службы пропустите команды stop и start.

~~~powershell
.\.venv\Scripts\python.exe manage.py stop
~~~

После перезагрузки выполните

~~~powershell
.\.venv\Scripts\python.exe manage.py start
.\.venv\Scripts\python.exe run.py
~~~

При ошибке подключения проверьте адрес и порт DATABASE_URL, состояние службы или .local/server.log. Для обновления схемы запустите `.\.venv\Scripts\python.exe -m alembic upgrade head`. Flask работает в режиме разработки с отключённой отладкой. Не открывайте порты в сеть.

## Как работать и показать систему

1. Войдите как manager. В «Площадях» выберите дату и «Свободно». Добавьте помещение с уникальным номером, этажом 1, площадью 40 и ставкой 1500. В «Арендаторах» создайте карточку с вымышленным ИНН из 10 или 12 цифр. Обе карточки можно изменить, включая состояние архива.
2. В «Договорах» оформите договор с 16 апреля до 1 мая 2026 года. Последний день аренды — 30 апреля. При выборе помещения подставляется ставка, её можно изменить. Повторите попытку на то же помещение с другим номером. Система сообщит о конфликте.
3. Откройте договор по номеру, создайте начисление за апрель со сроком 25 апреля. Проверьте сумму 30 000 ₽. В «Платежах» выберите это начисление и внесите 20 000 ₽ от 22 апреля.
4. В карточке и «Отчётах» проверьте остаток 10 000 ₽ по этому договору на 25 и 26 апреля. Статус сменится на «Просрочено». В комплекте уже есть такой пример Д-001, поэтому после ручного повтора общий долг увеличится. Для демонстрации без изменений откройте [отчёт](http://127.0.0.1:5000/reports?start=2026-04-01&at=2026-04-26).
5. Продлите срок новым номером. В новой карточке выберите досрочное прекращение внутри срока до создания начислений. Проверьте связь с предыдущим договором и исходную дату. Записи начислений и платежей неизменяемы.
6. Выйдите, сравните доступ landlord и admin. Администратор в «Пользователях» создаёт сотрудников, назначает роль, блокирует вход и меняет пароль другого сотрудника. Пустое поле при изменении сохраняет пароль. Собственную учётную запись изменяет второй администратор. Проверьте «Журнал действий».

## Проверки и обслуживание

Для разработки следуйте [правилам работы с Git](docs/git.md). При сбое запуска переносной версии PostgreSQL проверьте журнал запуска `.local/startup.log` и журнал сервера `.local/server.log`. Для диагностики в PowerShell можно выполнить следующие команды из корня проекта.

~~~powershell
Get-Content .local/startup.log -Tail 10
Get-Content .local/server.log -Tail 10
~~~

Для запуска тестов, замеров и резервного копирования выполните команды ниже.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe benchmark.py
.\.venv\Scripts\python.exe manage.py backup
~~~

Тесты и замеры создают уникальные схемы в rentspace_test и удаляют только эти схемы. Замер обновляет docs/benchmark.md. При резервировании приостановите ввод данных. Команда backup создаёт файл backups с расширением .dump, затем восстанавливает его через pg_restore в новую БД restore_ с отметкой времени и сравнивает содержимое таблиц. Сохраните копию отдельно в защищённом месте. Для восстановления ранее сохранённой копии в новую базу выполните следующие команды с паролем postgres из .local/postgres.pw или паролем службы. После проверки назначьте имя новой БД в конце DATABASE_URL и перезапустите Flask.

~~~powershell
$bin = '.\.local\pgsql\bin'
$port = 55432
$file = (Get-ChildItem backups\*.dump | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
$name = 'restore_' + (Get-Date -Format yyyyMMddHHmmss)
& "$bin\createdb.exe" -h 127.0.0.1 -p $port -U postgres -O rentspace $name
if ($LASTEXITCODE -eq 0) {
    & "$bin\pg_restore.exe" -h 127.0.0.1 -p $port -U postgres --role=rentspace -O -e -d $name $file
}
~~~

Отдельная проверка установки требует Git, Python и доступа к зависимостям. Команда `.\.venv\Scripts\python.exe -m pytest -v tests/install_check.py` клонирует локальный HEAD в новую папку внутри .local, разворачивает PostgreSQL на отдельном порту, дважды запускает demo и проверяет вход после перезапуска. Копия остаётся локальной, тестовый кластер останавливается.

Для браузерной проверки нужны работающий сервер, Chrome, неизменённые демонстрационные записи и начальные пароли. Запускайте только на вымышленных данных, снимки перезаписываются.

~~~powershell
.\.venv\Scripts\python.exe -m pip install playwright==1.66.0
.\.venv\Scripts\python.exe browser_check.py
~~~

После появления HTTPS-адреса репозитория можно получить qr.png без отправки данных в сеть.

~~~powershell
$url = Read-Host 'URL репозитория'
.\.venv\Scripts\python.exe manage.py qr $url
~~~

[Требования и архитектура](docs/requirements.md) · [Результаты](docs/results.md) · [Замеры и планы SQL](docs/benchmark.md) · [Снимки](docs/screenshots)

