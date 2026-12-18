<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="UTF-8">
  <title>Сповіщення про небезпечний рівень забруднення</title>
</head>
<body>
  <h2>Небезпечний рівень забруднення повітря: ${station_name}</h2>
  <p>Вітаємо, <strong>${user.name}</strong>!</p>
  <p>На станції, на яку ви підписані, зафіксовано перевищення критичного порогу.</p>
  <table cellpadding="6" style="border-collapse: collapse;">
    <tr>
      <th align="left">Показник</th>
      <th align="left">Значення</th>
      <th align="left">Поріг</th>
      <th align="left">Початок (Київ)</th>
    </tr>
    % for item in incidents:
    <tr>
      <td>${item["name"]}</td>
      <td>${item["value"]}</td>
      <td>${item["threshold"]}</td>
      <td>${item["detected_at"]}</td>
    </tr>
    % endfor
  </table>
  <p>Рекомендуємо скоротити перебування на вулиці та перевірити актуальні дані в системі моніторингу.</p>
  <p style="color: #777; font-size: 12px;">Лист надсилається один раз на епізод забруднення.
  Вимкнути сповіщення можна в кабінеті підписок.</p>
</body>
</html>
