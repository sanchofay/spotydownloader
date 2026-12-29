# Spoty Downloader

GUI для Windows 10/11: вставляете ссылку на трек, альбом или плейлист Spotify — программа скачивает аудио в `.m4a` с тегами и обложкой. Под капотом — [spotDL](https://github.com/spotDL/spotify-downloader): звук берётся с YouTube Music, а название, артист, альбом и обложка — из Spotify.

> Только для личного использования. Аудио из Spotify напрямую не скачивается — источником звука служит YouTube Music.

## Установка и запуск

1. Установите Python 3.11 или новее (лучше 3.12/3.13), обязательно с галкой **Add python.exe to PATH**.
2. Скачайте архив нужной версии со страницы [Releases](https://github.com/sanchofay/spotydownloadertwo/releases) и распакуйте его.
3. Один раз запустите `install.bat` — он поставит spotDL, yt-dlp, ffmpeg и Deno.
4. Запускайте программу через `run.bat`.

Файлы сохраняются по схеме: `Music/Артист/Альбом/01. Название.m4a` или сразу все подряд в корневую папку `Music/Исполнитель -  Название.m4a`

## Релизы

Каждая версия упакована в **один zip-архив** `spotydownloader_vX.Y.zip` — внутри все файлы этой версии. Скачивайте архив целиком, а не набор отдельных файлов.

| Версия | Архив |
| ------ | ----- |
| v1.0 | `spotydownloader_v1.0.zip` |
| v2.0 | `spotydownloader_v2.0.zip` |
| v2.1 | `spotydownloader_v2.1.zip` |
| v2.2 | `spotydownloader_v2.2.zip` |
| v3.0 | `spotydownloader_v3.0.zip` |
| v4.1 | `spotydownloader_v4.1.zip` |
| v4.2 | `spotydownloader_v4.2.zip` |
| v4.3 | `spotydownloader_v4.3.zip` |
| v5.0 | `spotydownloader_v5.0.zip` |
| v5.1 | `spotydownloader_v5.1.zip` |

Последняя версия — **v5.1**.
