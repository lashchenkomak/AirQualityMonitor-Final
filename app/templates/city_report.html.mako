<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="UTF-8">
  <style>
    /* xhtml2pdf has no Cyrillic in its built-in fonts: register DejaVu for
       regular and bold text and set it on every element explicitly. */
    @font-face { font-family: "DejaVuSans"; src: url("${font_path}"); }
    @font-face { font-family: "DejaVuSans"; src: url("${font_bold_path}"); font-weight: bold; }
    @page { size: a4 portrait; margin: 1.6cm 1.4cm 1.6cm 1.4cm;
            @frame footer { -pdf-frame-content: page-footer; bottom: 0.6cm; height: 0.6cm; left: 1.4cm; right: 1.4cm; } }
    body, h1, h2, table, th, td, strong, div, p, span { font-family: "DejaVuSans"; }
    body { font-size: 10px; color: #222; }
    h1 { font-size: 17px; margin-bottom: 4px; }
    h2 { font-size: 13px; margin-top: 16px; border-bottom: 1px solid #ccc; padding-bottom: 4px; }
    .meta { color: #555; margin-bottom: 10px; }
    .note { color: #666; font-size: 9px; }
    table { width: 100%; margin-top: 6px; }
    th, td { border: 1px solid #ccc; padding: 4px 5px; text-align: left; }
    th { background-color: #f0f3f7; font-weight: bold; }
    td.num, th.num { text-align: right; }
    #page-footer { color: #888; font-size: 8px; text-align: right; }
  </style>
</head>
<body>
  <div id="page-footer">AirQualityMonitor · ${station.name} · сторінка <pdf:pagenumber> з <pdf:pagecount></div>

  <h1>Екологічний звіт стану якості повітря</h1>
  <div class="meta">
    <strong>Станція / місто:</strong> ${station.name} (${station.latitude}, ${station.longitude})<br>
    <strong>Період звіту:</strong> ${period}<br>
    <strong>Сформовано:</strong> ${generated_at}<br>
    <span class="note">Час і календарні доби — за київським часом. Концентрації — у ${unit}. Джерело даних: Open-Meteo (модель CAMS).</span>
  </div>

  <h2>1. Добові агреговані показники</h2>
  % if summaries:
  <table repeat="1">
    <thead>
      <tr>
        <th>Дата</th>
        <th class="num">Мін. PM2.5</th>
        <th class="num">Сер. PM2.5</th>
        <th class="num">Макс. PM2.5</th>
        <th class="num">Мін. PM10</th>
        <th class="num">Сер. PM10</th>
        <th class="num">Макс. PM10</th>
        <th class="num">Найгірший EAQI</th>
        <th>Рівень небезпеки</th>
      </tr>
    </thead>
    <tbody>
      % for row in summaries:
      <tr>
        <td>${row["date"]}</td>
        <td class="num">${row["min_pm2_5"]}</td>
        <td class="num">${row["avg_pm2_5"]}</td>
        <td class="num">${row["max_pm2_5"]}</td>
        <td class="num">${row["min_pm10"]}</td>
        <td class="num">${row["avg_pm10"]}</td>
        <td class="num">${row["max_pm10"]}</td>
        <td class="num">${row["worst_aqi"]}</td>
        <td>${row["hazard"]}</td>
      </tr>
      % endfor
    </tbody>
  </table>
  % else:
  <p>За обраний період добові агреговані дані відсутні.</p>
  % endif

  <h2>2. Зафіксовані інциденти, перевищення ГДК та аномальні стрибки</h2>
  % if incidents:
  <table repeat="1">
    <thead>
      <tr>
        <th>Показник / подія</th>
        <th>Значення</th>
        <th>Поріг</th>
        <th>Виявлено</th>
        <th>Завершено</th>
      </tr>
    </thead>
    <tbody>
      % for inc in incidents:
      <tr>
        <td>${inc["name"]}</td>
        <td>${inc["value"]}</td>
        <td>${inc["threshold"]}</td>
        <td>${inc["detected_at"]}</td>
        <td>${inc["resolved_at"]}</td>
      </tr>
      % endfor
    </tbody>
  </table>
  <p class="note">Смог — одночасне перевищення критичного порогу щонайменше двома забруднювачами.
  Аномальний стрибок — значення щонайменше вдвічі вище ковзного середнього за попередні 24 години.</p>
  % else:
  <p>Перевищень порогових нормативів і аномальних стрибків за обраний період не зафіксовано.</p>
  % endif
</body>
</html>
