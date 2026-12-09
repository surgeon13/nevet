// How items look on the registers (pos.js) and the self-service screen (kiosk.js): an emoji picked by the item's name
// (an item whose name starts with its own emoji keeps it), and a colour for each section.
(function () {
  'use strict';
  var EMOJI = [[/beer|lager|ale\b|ipa|stout/, '🍺'], [/wine|prosecco/, '🍷'], [/cocktail|spritz|mojito/, '🍸'], [/cider/, '🍏'], [/coffee|espresso|latte|cappuccino/, '☕'],
    [/tea\b|chai/, '🍵'], [/water/, '💧'], [/juice|lemonade/, '🧃'], [/soft|soda|cola|energy|drink/, '🥤'], [/shot|whisk|vodka|arak/, '🥃'], [/ice ?cream|gelato/, '🍦'],
    [/cake|dessert|brownie|cookie/, '🍰'], [/pizza/, '🍕'], [/burger/, '🍔'], [/falafel/, '🧆'], [/sabich|pita|sandwich|toast/, '🥙'], [/salad/, '🥗'], [/bread|dip|hummus/, '🥖'],
    [/fries|chips/, '🍟'], [/snack|popcorn|nuts/, '🍿'], [/soup/, '🍲'], [/kid/, '🧒'], [/main|dish|plate|meal/, '🍽️'], [/egg/, '🥚'], [/tomato/, '🍅'], [/vegetable|veg|carrot/, '🥕'],
    [/herb|basil|mint/, '🌿'], [/seedling|plant|sapling/, '🌱'], [/flower/, '🌻'], [/honey/, '🍯'], [/fruit|apple|orange/, '🍊'], [/compost|worm/, '🪱'], [/t-?shirt|tee|tank/, '👕'],
    [/hoodie|sweater|jacket/, '🧥'], [/hat|cap/, '🧢'], [/sock/, '🧦'], [/bag|tote/, '👜'], [/sticker|poster/, '🖼️'], [/cup/, '🥤'], [/token/, '🪙'], [/entry|ticket|door/, '🎟️'],
    [/guest/, '📝'], [/locker/, '🔐'], [/member|card|pass/, '🪪'], [/ice\b/, '🧊']];
  function emojiOf(it) {
    var m = /^\p{Extended_Pictographic}/u.exec(it.item);
    if (m) return '';                                  // (it has its own)
    var n = it.item.toLowerCase();
    for (var i = 0; i < EMOJI.length; i++) if (EMOJI[i][0].test(n)) return EMOJI[i][1];
    return '';
  }
  function hueOf(text) { var h = 0; for (var i = 0; i < (text || '').length; i++) h = (h * 31 + text.charCodeAt(i)) % 360; return h; }
  window.NevetLook = { emoji: emojiOf, hue: hueOf };
})();
