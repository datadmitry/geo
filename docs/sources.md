# Библиотека проекта «До двери»

Подборка к исследованию, собранная к 5 декабря 2026 года. Внутри — первоисточники из обзора Яндекс Карт и Google Maps, близкие научные работы, источники данных и материалы олимпиады. У записей приведён вопрос, ради которого стоит открыть оригинал. Повторы одной публикации на разных региональных сайтах и перепечатки пресс-релизов объединены.

**Если есть только полчаса.** Прочитай разбор Владислава Эма про ошибки отметки «Доступный вход», посмотри на типы меток в API Project Sidewalk, затем открой первые страницы статьи Askari и соавторов. После этого разбери рисунок с развилкой в [пошаговом плане](start.md). Эти четыре действия дадут пример действующей технологии, исходные данные, способ их проверить и первую модель.

Отдельная записка о выборе мест для пандусов содержит кейсы банков, сравнение моделей, условия использования Народной карты и проверку тегов у метро «Бауманская». [Исследование и московская выборка](ramp-locations.md)

## Яндекс Карты

| Материал | Что взять в проект |
|---|---|
| Яндекс, 2022. [Сбор сведений о доступности организаций](https://yandex.ru/company/news/06-07-2022) | Кто сообщает об атрибутах места и почему общая оценка посетителя может скрывать препятствие у входа. |
| Яндекс, 2024. [Настройка пешеходных маршрутов](https://yandex.ru/company/news/01-16-10-2024) | Поиск пути с меньшими подъёмами уже существует. В обзоре аналогов укажи, какую добавочную информацию получит пользователь нашего проекта. |
| Яндекс, 2025. [Как 40 тысяч пандусов учли в пешеходной маршрутизации](https://yandex.ru/company/news/01-12-02-2025) | Происхождение данных, проверка картографами и поведение опции обхода лестниц. Наличие пандуса оставляет открытым вопрос, подходит ли он конкретному человеку. |
| Яндекс, 2025. [Доступность более 900 вокзалов, аэропортов и станций](https://www.yandex.ru/company/news/02-27-03-2025) | Какие свойства описывают транспортный объект: лифт, дверь, кнопка вызова. |
| Яндекс, март 2026. [ИИ оценивает входы в заведения](https://www.yandex.ru/company/news/12-03-2026-02) | Старт технологии с кафе и ресторанов, сопоставление изображений и пользовательских данных. |
| Владислав Эм, команда Карт. [Инженерный разбор классификации входов](https://habr.com/ru/amp/publications/1009200/) | Отбор подходящего кадра, вопросы к модели, перепроверка расхождений и эксперимент с покрытием и точностью. Эксперимент касался выбора заведений. |
| Яндекс, июнь 2026. [Расширение анализа входов по России](https://yandex.ru/company/news/05-06-2026-01) | Свыше 5 млн снимков, около 2 млн обследованных по фото организаций. Масштаб обработки, актуализация по новым фото и итоговая отметка имеют разный смысл. |
| Яндекс. [Правила разметки организаций](https://yandex.ru/support/nmaps/ru/cat_organizations_rul2) · [Справка по вариантам маршрутов](https://yandex.ru/support/m-maps/ru/route-transport) · [Обзор функций доступности](https://inclusion.yandex.ru/) | Проверь определения признаков. Отметка о доступном входе в организацию может относиться только к одной двери. |
| Команда Яндекса. [Как устроен робот-доставщик](https://habr.com/ru/companies/yandex/articles/845958/) | Смежная инженерная задача. У робота есть сенсоры и подробная карта, у школьного прототипа — открытые записи с разной полнотой. |

## Google Maps и Google Research

| Материал | Что взять в проект |
|---|---|
| Google Maps, 2017–2020. [Building a map for everyone](https://blog.google/products-and-platforms/products/maps/building-map-everyone/) · [Accessible Places](https://blog.google/products-and-platforms/products/maps/wheelchair-accessible-places-google-maps/) | Как ответы участников и владельцев превращаются в свойства входа, посадочных мест и парковки. |
| Google Maps, 2018. [Доступные маршруты общественного транспорта](https://blog.google/products-and-platforms/products/maps/introducing-wheelchair-accessible-routes-transit-navigation/) | Почему важна связность цепочки пересадок. |
| Google Maps, 2021. [A smoother ride and a more detailed Map thanks to AI](https://blog.google/products-and-platforms/products/maps/google-maps-101-ai-power-new-features-io-2021/) · [Уличные детали на карте](https://support.google.com/maps/answer/10311344?hl=en) | Распознавание тротуаров, переходов и островков безопасности по нескольким видам изображений. Покрытие зависит от города. |
| Google, 2023. [Доступные пешеходные маршруты](https://blog.google/company-news/outreach-and-initiatives/accessibility/making-daily-tasks-accessible/) · [Справка Maps](https://support.google.com/maps/answer/6396990?hl=en) | Вариант без лестниц в местах, где есть данные. Сверяй платформу, географию и вид транспорта. |
| Google Maps, 2023. [Как построен Immersive View for Routes](https://blog.google/products-and-platforms/products/maps/google-maps-immersive-view-routes/) | Совмещение видов с воздуха и улицы, распознавание входов, построение 3D-сцены. Аналог для этапа предварительного осмотра. |
| Google, 2024. [Обновления доступности к GAAD](https://blog.google/company-news/outreach-and-initiatives/accessibility/ai-accessibility-update-gaad-2024/) · [Навигация в Париже во время Паралимпиады](https://blog.google/products-and-platforms/products/search/paris-paralympic-games-google-features/) | Голосовые подсказки и пример сообщений об отключении лифтов на станциях. Исторический снимок подтверждает наличие оборудования на дату съёмки, оперативный статус требует другого источника. |
| Google Maps, 2026. [Gemini в пешей навигации](https://blog.google/products-and-platforms/products/maps/gemini-navigation-biking-walking/) · [Ask Maps и Immersive Navigation](https://blog.google/products-and-platforms/products/maps/ask-maps-immersive-navigation/) · [Расширение в Европе](https://blog.google/products-and-platforms/products/maps/ask-maps-is-coming-to-europe/) | Разговорный запрос о месте, персональные предпочтения и подсказки в пути. В мартовском материале Immersive Navigation описан для автомобильной навигации. |
| Google Maps, 2026. [Сценарии Ask Maps в Индии](https://blog.google/intl/en-in/products/explore-communicate/ask-anything-about-any-place-on-maps-with-gemini/) · [Обновление с транспортными данными](https://blog.google/intl/en-in/products/ask-maps-gets-more-helpful-in-india/) | Примеры запроса с ограничением на ходьбу и сведений о конкретной поездке. |
| Google Research, UIST 2025. [StreetReaderAI](https://research.google/pubs/streetviewai-making-street-view-accessible-using-context-aware-multimodal-ai/) | Прототип дистанционного осмотра улицы с голосовыми вопросами. Авторы исследовали опыт незрячих участников. [Локальный PDF](papers/streetviewai-2025.pdf) · [arXiv](https://arxiv.org/abs/2508.08524) |
| Google Research, 2026. [Teaching AI to read a map](https://research.google/blog/teaching-ai-to-read-a-map/) · [Статья MapTrace](https://arxiv.org/abs/2512.19609) · [Набор данных](https://huggingface.co/datasets/google/MapTrace) | Модель может узнать объект, но ошибиться в том, какие пути соединяются. Авторы отдельно проверяют геометрию маршрута. [Локальный PDF](papers/maptrace.pdf) |
| Google Maps Platform. [Street View Insights](https://developers.google.com/maps/documentation/street-view-insights/overview) · [Детализация сети для разработчиков](https://developers.google.com/maps/comms/msa-road-level-details) | Документация для разбора технологии. Для воспроизводимого baseline подойдут перечисленные ниже открытые выгрузки. |

## Научные работы и ближайшие аналоги

### Маршрут, препятствия и цена проверки

- **Papadimitriou и Yannakakis, 1991.** В задаче Canadian Traveller путешественник узнаёт о закрытом участке лишь по пути. Прочитай постановку и сравни с нашим условием: перед выходом можно получить несколько ответов из базы. [Shortest paths without a map](https://www.sciencedirect.com/science/article/pii/0304397591902632)
- **Meyerson и Tagiku, 2009.** Как добавление связей меняет средние расстояния в сети. Теоретический аналог первоначальной идеи о приоритетах городского ремонта. [Minimizing Average Shortest Path Distances via Shortcut Edge Addition](https://research.google/pubs/minimizing-average-shortest-path-distances-via-shortcut-edge-addition/)
- **Dellin и Srinivasa, 2016.** Семейство алгоритмов LazySP исследует, какие рёбра графа проверять, если проверка дорога. Это ближайший алгоритмический аналог для проекта. [Оригинал, PDF](https://publications.ri.cmu.edu/storage/publications/pub_files/2016/3/paper-lazysp.pdf)
- **Kasemsuppakorn и Karimi, 2009.** Пользователь задаёт предпочтения к уклонам, ступеням и состоянию тротуара. Исторический пример персонализированного маршрута. [Personalised routing for wheelchair navigation](https://www.tandfonline.com/doi/full/10.1080/17489720902837936)
- **Граф из совместно собранных геоданных.** Как представить тротуары и переходы с достаточной детализацией для людей с разными ограничениями. [Generation of a tailored routing network](https://www.sciencedirect.com/science/article/pii/S0143622813002804)
- **Оценка пригодности OSM для специальной маршрутизации.** Какие свойства известны в разных городах и как проверять полноту. [Case Study of OpenStreetMap for Routing of People with Limited Mobility](https://www.mdpi.com/2071-1050/9/6/997)
- **Модели доступности, 2025.** Уклон, ширина, бордюры и покрытие влияют на выбор пути; влияние участка может зависеть от его длины. [Accessibility routing model](https://doi.org/10.1016/j.urbmob.2025.100164) · [Adaptive weighting for sidewalk accessibility](https://pubmed.ncbi.nlm.nih.gov/39801989/)
- **Обзор приоритетов ремонта съездов.** Для исходной идеи «где первым снизить бордюр» уже существуют критерии и практические подходы. [Curb ramp and accessibility element upgrade prioritization](https://www.jacces.catac.upc.es/index.php/jacces/article/view/334)
- **Критерии доступного обхода, 2026.** Исследование канадских практик и обсуждение требований к временным обходам. [Key Criteria for Accessible Sidewalk Detour Planning](https://www.mdpi.com/2073-445X/15/9/1538)
- **Сравнение маршрутов разных платформ, 2026.** Почему одинаковые начало и конец могут давать разные результаты и почему важно фиксировать версию данных. [Predicting pedestrian routing variability among web-based platforms](https://www.sciencedirect.com/science/article/pii/S0966692326001420)
- **AccessMap, Вашингтонский университет.** Маршруты с учётом допустимого уклона, съездов и предпочтений человека. [Описание команды](https://tcat.cs.washington.edu/accessmap/) · [Действующая карта](https://wa.accessmap.app/) · [Городской планировщик Сиэтла](https://seattle.gov/transportation/projects-and-programs/programs/ada-program/accessible-route-planner)

### Что можно узнать из снимка и как проверить разметку

- **Project Sidewalk.** Дистанционная разметка препятствий и взаимная проверка наблюдений. Это академический проект университетов. [Лаборатория и список публикаций](https://makeabilitylab.cs.washington.edu/projects/sidewalk/) · [О проекте](https://sidewalk-dc.cs.washington.edu/about)
- **Hara и соавторы.** Ранняя работа о краудсорсинге и Street View. Авторы изучают, какие категории препятствий можно распознать удалённо. [Combining Crowdsourcing and Google Street View](https://kotarohara.com/publications/combining-crowdsourcing-and-google-street-view-to-identify-street-level-accessibility-problems-1)
- **Опыт применения Project Sidewalk, 2024.** Зачем локальному сообществу нужны метки и как устроена их проверка. [Исследование на CHI](https://doi.org/10.1145/3613904.3642003) · [Harnessing citizen science](https://www.tandfonline.com/doi/full/10.1080/10790268.2024.2341553)
- **Askari и соавторы, 2025.** Сравнение дистанционной разметки и муниципальных наблюдений в Сиэтле и округе Дюпейдж. Пример для выбора контрольных данных, сопоставления дат и разбора расхождений. [Статья](https://doi.org/10.3390/urbansci9040130) · [Локальный PDF](papers/askari-2025.pdf)
- **Оценка полноты тротуаров OSM, 2026.** На примере штата Мэриленд исследователи сопоставляют карту и виды улиц. Оценку полноты надо заново измерять при смене региона. [Публикация CDC](https://www.cdc.gov/pcd/issues/2026/26_0255.htm)
- **Геометрия тротуара из уличных изображений.** Пример восстановления ширины свободного прохода со специальной геометрической обработкой снимков. [Converting street view images to land cover maps for metric mapping](https://www.sciencedirect.com/science/article/pii/S0198971522000527)
- **SmartWheels.** Городские особенности можно искать по инерциальным датчикам на коляске; это альтернативный способ сбора при наличии поездок и оборудования. [Статья](https://www.sciencedirect.com/science/article/pii/S1574119220300031)

### Что нужно самому человеку в поездке

- **Azimi и соавторы, 2026.** Онлайн-опрос пользователей колясок о предупреждениях и ориентирах в навигационных инструкциях. Пригодится, чтобы объяснить выбор подсказки до развилки. [Статья](https://www.mdpi.com/2220-9964/15/3/110) · [Локальный PDF](papers/azimi-2026.pdf)
- **Обзор факторов доступности, 2026.** Прочитай перед выбором ограничений профиля пользователя. [Assistive Navigation Technologies for Inclusive Mobility](https://www.mdpi.com/2220-9964/15/2/75)
- **Наблюдения за поездками с навигацией, 2026.** Отдельный тип доказательства — наблюдение реального поведения. Наш первый эксперимент измеряет модельные поездки. [Investigating navigational behavior of wheelchair users](https://doi.org/10.1080/17483107.2026.2665326)

## Данные

| Что взять | Как использовать и где получить |
|---|---|
| Project Sidewalk, Сиэтл | Из API можно получить точки, категории и группы меток в GeoJSON или CSV. Ищи CurbRamp и NoCurbRamp. Для контроля используй явно наблюдавшееся состояние и учитывай дату. Правила распространения исходных панорам указаны отдельно от правил для разметки. [API Сиэтла](https://sidewalk-sea.cs.washington.edu/api) · [Происхождение и условия](https://sidewalk-dc.cs.washington.edu/api) |
| Муниципальные данные Сиэтла | Выгрузи реестр съездов SDOT. Запись означает учтённый объект. Пустое место может означать неполноту реестра. [Реестр съездов](https://catalog.data.gov/dataset/curb-ramps-f6624) · [Путеводитель по данным города](https://www.seattle.gov/transportation/projects-and-programs/programs/pedestrian-program/sidewalk-accessibility-guide) |
| OpenSidewalks | Посмотри, как отдельно представлены тротуар, конец перехода и граница бордюра. [Схема и примеры](https://github.com/OpenSidewalks/OpenSidewalks-Schema) · [Пояснение Вашингтонского университета](https://sidewalks.washington.edu/2024/05/30/schema/) |
| OpenStreetMap и Geofabrik | Пешеходная сеть для российского пилота. Сохрани границы и дату выгрузки. На карте укажи © OpenStreetMap contributors. [Выгрузки России](https://download.geofabrik.de/russia/) · [Центральный федеральный округ](https://download.geofabrik.de/russia/central-fed-district.html) · [Условия использования данных](https://www.openstreetmap.org/copyright) |
| Mapillary | Для следующего этапа с изображениями. Поиск кадров в границах района, дата и направление камеры. До разработки оцени реальное покрытие нужной стороны улицы. [API](https://www.mapillary.com/developer/api-documentation/) · [Интерфейс Python SDK](https://mapillary.github.io/mapillary-python-sdk/docs/mapillary.interface/) |
| Открытые транспортные данные | Для проверки идеи российской демонстрации есть описание выгрузки московских вестибюлей. Перед использованием проверь первоисточник и дату обновления. Пример внешнего определения «без ступеней» даёт транспорт Лондона. [Каталог московских данных](https://data.apicrafter.ru/packages/datamos-metro) · [Схема TfL](https://content.tfl.gov.uk/step-free-tube-guide-map.pdf) |

## Смежные разработки из поиска

- Автономная работа приложения и доступность исходных данных оказываются важными в поездке без связи. [Офлайн-навигация Яндекс Карт](https://yandex.ru/company/news/16-09-2026-01)
- Разные способы получить информацию о среде: заранее изучить карту, услышать подсказку на улице или направить камеру на объект. [Голосовые подсказки Google](https://blog.google/company-news/outreach-and-initiatives/accessibility/accessibility-digital-world-and-beyond/) · [Lookout](https://blog.google/company-news/outreach-and-initiatives/accessibility/lookout-app-help-blind-and-visually-impaired-people-learn-about-their-surroundings/) · [Guided Vision, 2026](https://blog.google/innovation-and-ai/products/gemini-app/guided-vision-gemini-live/)
- История функций Google Maps и следующие шаги в разговорной навигации. [Обзор Maps к двадцатилетию](https://blog.google/products-and-platforms/products/maps/20-years-google-maps-20-features/) · [Обновление Ask Maps, август 2026](https://blog.google/products-and-platforms/products/maps/order-food-in-ask-maps/)
- Вашингтонский университет приводит примеры типичных ошибок разметчиков и более ранних исследований. Это материал для обсуждения ограничений даже при ручной проверке фотографии. [Пояснение авторов Project Sidewalk](https://www.washington.edu/news/2019/04/18/project-sidewalk/)

## Материалы олимпиады

- Страница профиля содержит ссылки на требования к ролику, редактируемый шаблон презентации и работы прошлых лет. [Профиль «Инженерное дело»](https://olymp.bmstu.ru/ru/engeneering-olymp)
- Длительность и критерии экспертной оценки на сезон 2026/27 указаны в регламенте. Памятка с техническими параметрами открывается со страницы текущего профиля; её файл расположен в каталоге прежнего сезона. [Регламент, стр. 9–10](https://olymp.bmstu.ru/sites/default/files/olymp2026-27/documents/Регламент.pdf#page=10) · [Памятка по записи, PDF](https://olymp.bmstu.ru/sites/default/files/olymp2024-25/other/Инструкция%20видео-визитка%20.pdf)
- Секция «Компьютерные системы» объединяет ИУ3 и ИУ6. Организаторы указывают срок сдачи видеовизитки до 10 января 2027 года. [Список секций](https://olymp.bmstu.ru/ru/spisok-kafedr) · [Объявление сезона](https://olymp.bmstu.ru/ru/news/2026/10/29/vazhnye-izmeneniya-v-olimpiade-shag-v-buduschee-po-profilyu-inzhenernoe-delo) · [Ответы организаторов](https://olymp.bmstu.ru/ru/FAQ)

## Полные тексты в репозитории

PDF сохранены без изменений. Названия работ, авторские сведения и исходные иллюстрации сохранены в самих файлах. Остальные записи библиотеки ведут к публикациям авторов, издателей и разработчиков.

| Файл и авторы | Первоисточник | Лицензия |
|---|---|---|
| [Validating Pedestrian Infrastructure Data](papers/askari-2025.pdf) — Sajad Askari, Devon Snyder, Chu Li, Michael Saugstad, Jon E. Froehlich, Yochai Eisenberg | [Urban Science, 2025](https://doi.org/10.3390/urbansci9040130) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Adapted Route Instructions](papers/azimi-2026.pdf) — Sanaz Azimi, Mir Abolfazl Mostafavi, Krista L. Best, Aurélie Dommes, Angélique Montuwy | [Копия в репозитории ÉTS, 2026](https://espace2.etsmtl.ca/id/eprint/33606/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [StreetReaderAI](papers/streetviewai-2025.pdf) — Jon E. Froehlich, Alex Fiannaca, Nimer Jaber, Victor Tsaran, Shaun Kane | [Авторская версия, 2025](https://arxiv.org/abs/2508.08524) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [MapTrace](papers/maptrace.pdf) — Artemis Panagopoulou, Aveek Purohit, Achin Kulshrestha, Soroosh Yazdani, Mohit Goyal | [Авторская версия](https://arxiv.org/abs/2512.19609) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
