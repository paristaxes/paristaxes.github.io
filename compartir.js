//COMPARTIR EN TWITTER
  
  var url = location.href.split("#")[0];
  var title = document.title;

  document.querySelector('a[data-share="x"]').href =
    "https://x.com/intent/post?text=" +
    encodeURIComponent(title) +
    "&url=" +
    encodeURIComponent(url);

  document.querySelector('a[data-share="x"]').target = "_blank";
  document.querySelector('a[data-share="x"]').rel = "noopener";
  