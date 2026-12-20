/*
 * Site-wide funding notice: while gifts over the last 30 days are below the monthly running
 * costs, a strip says so, and that without support the site will have to be shut down.
 *
 * One file for every surface: the reader (search/templates/base.html), the WordPress pages
 * and the React front page (rbt-sanctum/functions.php enqueues it from read.realbible.tech).
 * The total comes from read.realbible.tech/donations/totals/ (PayPal + crypto, last 30 days),
 * the same figure as the meter on /support/. Nothing shows if that can't be read, and nothing
 * shows on /support/ itself, which has the full meter.
 *
 * RUNNING is the "Running costs" total on /support/ (rbt-sanctum/page-support.php,
 * $rbt_support_budget['running']); change both together.
 */
(function () {
    'use strict';

    var RUNNING = 290;
    var API = 'https://read.realbible.tech/donations/totals/';
    var EVENTS = 'https://read.realbible.tech/funding-notice/event/';  // closes and clicks, counted for staff at /funding-notice/stats/
    var KEY = 'rbtFundingNoticeUntil';
    var QUIET_DAYS = 3;  // a closed notice comes back after this long
    var LANGS = ['am', 'ar', 'bn', 'cs', 'de', 'el', 'es', 'fa', 'fr', 'ha', 'he', 'hi', 'hr', 'hu', 'id', 'ig', 'it',
        'ja', 'ko', 'mr', 'nl', 'om', 'pa', 'pl', 'pt', 'ro', 'ru', 'sr', 'sv', 'sw', 'ta', 'th', 'tr', 'uk', 'ur', 'vi', 'yo', 'zh'];

    // Wording in every site language (translated 2026-12-20; {given}, {running}, {days} are filled in).
    var I18N = {
        en: {"t": "This site may have to shut down.", "l": "Gifts in the last 30 days: {given} of the {running} a month it costs to keep it running. Without enough support, it will have to be taken offline.", "s": "{given} of the {running} a month it needs to stay online has been given.", "g": "Keep it online", "h": "Hide for {days} days"},
        am: {"t": "ይህ ጣቢያ ሊዘጋ ይችላል።", "l": "ባለፉት 30 ቀናት የተሰጠ ስጦታ፦ ጣቢያውን ለማስቀጠል በወር ከሚያስፈልገው {running} ውስጥ {given}። በቂ ድጋፍ ካልተገኘ፣ ከመስመር ላይ ሊወርድ ይገባል።", "s": "በመስመር ላይ ለመቆየት በወር ከሚያስፈልገው {running} ውስጥ {given} ተሰጥቷል።", "g": "በመስመር ላይ ያቆዩት", "h": "ለ {days} ቀናት ደብቅ"},
        ar: {"t": "قد يتعين إغلاق هذا الموقع.", "l": "الهبات خلال آخر 30 يومًا: {given} من {running} شهريًا، وهي تكلفة استمرار تشغيله. من دون دعم كافٍ، سيتعين إيقافه.", "s": "تم تقديم {given} من {running} شهريًا اللازمة لبقائه على الإنترنت.", "g": "أبقِه على الإنترنت", "h": "إخفاء لمدة {days} أيام"},
        bn: {"t": "এই সাইটটি বন্ধ হয়ে যেতে পারে।", "l": "গত 30 দিনে উপহার: সাইটটি চালু রাখতে মাসে যে {running} লাগে, তার মধ্যে {given} পাওয়া গেছে। যথেষ্ট সাহায্য না হলে, এটি অফলাইনে নিতে হবে।", "s": "অনলাইনে থাকতে মাসে যে {running} প্রয়োজন, তার মধ্যে {given} দেওয়া হয়েছে।", "g": "অনলাইনে রাখুন", "h": "{days} দিনের জন্য লুকান"},
        cs: {"t": "Tento web možná bude muset být ukončen.", "l": "Dary za posledních 30 dní: {given} z {running} měsíčně, kolik stojí jeho provoz. Bez dostatečné podpory bude muset být stažen z internetu.", "s": "Bylo darováno {given} z {running} měsíčně potřebných k tomu, aby zůstal online.", "g": "Udržet ho online", "h": "Skrýt na {days} dní"},
        de: {"t": "Diese Seite muss möglicherweise eingestellt werden.", "l": "Spenden in den letzten 30 Tagen: {given} von den monatlich benötigten {running}, um sie am Laufen zu halten. Ohne genügend Hilfe muss sie offline genommen werden.", "s": "{given} von den monatlich benötigten {running}, um online zu bleiben, wurden gespendet.", "g": "Online halten", "h": "Für {days} Tage ausblenden"},
        el: {"t": "Αυτός ο ιστότοπος ίσως χρειαστεί να κλείσει.", "l": "Δωρεές τις τελευταίες 30 ημέρες: {given} από τα {running} τον μήνα που κοστίζει για να παραμένει σε λειτουργία. Χωρίς αρκετή βοήθεια, θα πρέπει να τεθεί εκτός σύνδεσης.", "s": "Έχουν δοθεί {given} από τα {running} τον μήνα που χρειάζεται για να παραμένει συνδεδεμένο.", "g": "Κρατήστε το συνδεδεμένο", "h": "Απόκρυψη για {days} ημέρες"},
        es: {"t": "Este sitio podría tener que cerrar.", "l": "Donaciones en los últimos 30 días: {given} de los {running} al mes que cuesta mantenerlo funcionando. Sin suficiente apoyo, tendrá que desconectarse.", "s": "Se han donado {given} de los {running} al mes que necesita para seguir en línea.", "g": "Mantenerlo en línea", "h": "Ocultar por {days} días"},
        fa: {"t": "ممکن است این سایت تعطیل شود.", "l": "کمک‌های ۳۰ روز گذشته: {given} از {running} در ماه که برای فعال نگه داشتن آن هزینه می‌شود. بدون حمایت کافی، باید از دسترس خارج شود.", "s": "{given} از {running} در ماه که برای آنلاین ماندن نیاز دارد، اهدا شده است.", "g": "آن را آنلاین نگه دارید", "h": "پنهان کردن برای {days} روز"},
        fr: {"t": "Ce site pourrait devoir fermer.", "l": "Dons des 30 derniers jours : {given} sur les {running} par mois nécessaires pour le maintenir en ligne. Sans assez de soutien, il devra être mis hors ligne.", "s": "{given} sur les {running} par mois nécessaires pour rester en ligne ont été donnés.", "g": "Le garder en ligne", "h": "Masquer pendant {days} jours"},
        ha: {"t": "Wataƙila wannan shafin zai rufe.", "l": "Gudummawa a cikin kwanaki 30 da suka wuce: {given} daga cikin {running} a wata da ake buƙata don ci gaba da gudanar da shi. Ba tare da isasshen taimako ba, za a cire shi daga intanet.", "s": "An bayar da {given} daga cikin {running} a wata da yake buƙata domin ya ci gaba da kasancewa a intanet.", "g": "Ci gaba da kasancewa a intanet", "h": "Ɓoye na kwanaki {days}"},
        he: {"t": "ייתכן שאתר זה יצטרך להיסגר.", "l": "תרומות ב-30 הימים האחרונים: {given} מתוך {running} לחודש, העלות של המשך הפעלתו. ללא תמיכה מספקת, יהיה צורך להוריד אותו מהרשת.", "s": "נתרמו {given} מתוך {running} לחודש הדרושים כדי שיישאר באינטרנט.", "g": "השאירו אותו באינטרנט", "h": "הסתרה למשך {days} ימים"},
        hi: {"t": "इस साइट को बंद करना पड़ सकता है।", "l": "पिछले 30 दिनों में उपहार: इसे चलाए रखने के लिए प्रति माह लगने वाले {running} में से {given}। पर्याप्त सहायता के बिना, इसे ऑफ़लाइन करना पड़ेगा।", "s": "इसे ऑनलाइन रहने के लिए प्रति माह आवश्यक {running} में से {given} दिए गए हैं।", "g": "इसे ऑनलाइन रखें", "h": "{days} दिनों के लिए छिपाएँ"},
        hr: {"t": "Ova stranica bi se možda morala ugasiti.", "l": "Donacije u posljednjih 30 dana: {given} od {running} mjesečno koliko košta održavanje. Bez dovoljno podrške, morat će biti uklonjena s interneta.", "s": "Donirano je {given} od {running} mjesečno potrebnih da ostane online.", "g": "Održite je online", "h": "Sakrij na {days} dana"},
        hu: {"t": "Lehet, hogy ezt az oldalt le kell állítani.", "l": "Adományok az elmúlt 30 napban: {given} a működtetéshez szükséges havi {running} összegből. Elegendő támogatás nélkül le kell állítani.", "s": "A működéshez szükséges havi {running} összegből {given} érkezett be.", "g": "Tartsd online", "h": "Elrejtés {days} napra"},
        id: {"t": "Situs ini mungkin harus ditutup.", "l": "Donasi dalam 30 hari terakhir: {given} dari {running} per bulan yang dibutuhkan untuk tetap berjalan. Tanpa dukungan yang cukup, situs ini harus dihapus dari internet.", "s": "{given} dari {running} per bulan yang dibutuhkan agar tetap online telah diberikan.", "g": "Tetap online", "h": "Sembunyikan selama {days} hari"},
        ig: {"t": "Ebe nrụọrụ a nwere ike mechie.", "l": "Onyinye n'ime ụbọchị 30 gara aga: {given} n'ime {running} kwa ọnwa ọ na-efu iji mee ka ọ na-arụ ọrụ. Enweghị nkwado zuru ezu, a ga-ewepụ ya n'ịntanetị.", "s": "Enyela {given} n'ime {running} kwa ọnwa ọ chọrọ iji nọgide n'ịntanetị.", "g": "Mee ka ọ nọgide n'ịntanetị", "h": "Zoo maka ụbọchị {days}"},
        it: {"t": "Questo sito potrebbe dover chiudere.", "l": "Donazioni negli ultimi 30 giorni: {given} dei {running} al mese necessari per mantenerlo attivo. Senza sufficiente supporto, dovrà essere rimosso da internet.", "s": "Sono stati donati {given} dei {running} al mese necessari per mantenerlo online.", "g": "Tienilo online", "h": "Nascondi per {days} giorni"},
        ja: {"t": "このサイトは閉鎖しなければならないかもしれません。", "l": "過去30日間の寄付: 運営に毎月必要な{running}のうち{given}。十分な支援がなければ、サイトを停止せざるを得ません。", "s": "オンライン維持に毎月必要な{running}のうち{given}が寄付されました。", "g": "オンラインを維持する", "h": "{days}日間非表示"},
        ko: {"t": "이 사이트는 운영을 중단해야 할 수도 있습니다.", "l": "지난 30일간의 기부: 운영에 매달 {running}이(가) 필요하며, 그중 {given}이(가) 모였습니다. 충분한 후원이 없으면 사이트를 폐쇄해야 합니다.", "s": "온라인 유지를 위해 매달 필요한 {running} 중 {given}이(가) 기부되었습니다.", "g": "온라인 유지하기", "h": "{days}일 동안 숨기기"},
        mr: {"t": "ही साइट बंद करावी लागू शकते.", "l": "मागील 30 दिवसांतील देणग्या: साइट चालू ठेवण्यासाठी दरमहा लागणाऱ्या {running} पैकी {given}. पुरेशी मदत नसल्यास, ती ऑफलाइन करावी लागेल.", "s": "ऑनलाइन राहण्यासाठी दरमहा लागणाऱ्या {running} पैकी {given} देण्यात आले आहेत.", "g": "ती ऑनलाइन ठेवा", "h": "{days} दिवसांसाठी लपवा"},
        nl: {"t": "Deze site moet mogelijk worden gesloten.", "l": "Giften in de afgelopen 30 dagen: {given} van de {running} per maand die nodig is om de site draaiende te houden. Zonder voldoende hulp moet de site offline worden gehaald.", "s": "{given} van de {running} per maand die nodig is om online te blijven, is gegeven.", "g": "Houd het online", "h": "Verberg gedurende {days} dagen"},
        om: {"t": "Marsariitiin kun cufamuu qabaachuu mala.", "l": "Guyyoota 30 darban keessatti kenname: ji'atti akka itti fufuuf {running} keessaa {given}. Gargaarsi gahaan yoo hin jirre, interneeta irraa cufamuu qaba.", "s": "Ji'atti interneetarra turuuf kan barbaachisu {running} keessaa {given} kennameera.", "g": "Interneetarra tursiisi", "h": "Guyyoota {days}f dhoksi"},
        pa: {"t": "ਇਹ ਸਾਈਟ ਬੰਦ ਹੋ ਸਕਦੀ ਹੈ।", "l": "ਪਿਛਲੇ 30 ਦਿਨਾਂ ਵਿੱਚ ਦਾਨ: ਇਸਨੂੰ ਚਲਦਾ ਰੱਖਣ ਲਈ ਮਹੀਨੇ ਦੇ {running} ਵਿੱਚੋਂ {given}। ਕਾਫ਼ੀ ਮਦਦ ਤੋਂ ਬਿਨਾਂ, ਇਸਨੂੰ ਆਫਲਾਈਨ ਕਰਨਾ ਪਵੇਗਾ।", "s": "ਇਸਨੂੰ ਆਨਲਾਈਨ ਰੱਖਣ ਲਈ ਲੋੜੀਂਦੇ ਮਹੀਨੇ ਦੇ {running} ਵਿੱਚੋਂ {given} ਦਿੱਤੇ ਗਏ ਹਨ।", "g": "ਇਸਨੂੰ ਆਨਲਾਈਨ ਰੱਖੋ", "h": "{days} ਦਿਨਾਂ ਲਈ ਲੁਕਾਓ"},
        pl: {"t": "Ta strona może zostać zamknięta.", "l": "Darowizny z ostatnich 30 dni: {given} z {running} miesięcznie, których potrzeba na jej utrzymanie. Bez wystarczającego wsparcia będzie musiała zostać wyłączona.", "s": "Zebrano {given} z {running} miesięcznie, których potrzeba, by pozostała online.", "g": "Utrzymaj ją online", "h": "Ukryj na {days} dni"},
        pt: {"t": "Este site talvez tenha que ser encerrado.", "l": "Doações nos últimos 30 dias: {given} dos {running} por mês que custa para mantê-lo funcionando. Sem apoio suficiente, ele terá que sair do ar.", "s": "Foram doados {given} dos {running} por mês necessários para mantê-lo online.", "g": "Mantenha-o online", "h": "Ocultar por {days} dias"},
        ro: {"t": "Este posibil ca acest site să trebuiască să se închidă.", "l": "Donații în ultimele 30 de zile: {given} din cei {running} pe lună necesari pentru a-l menține activ. Fără suficient sprijin, va trebui scos offline.", "s": "S-au donat {given} din cei {running} pe lună necesari pentru a rămâne online.", "g": "Menține-l online", "h": "Ascunde pentru {days} zile"},
        ru: {"t": "Этот сайт, возможно, придётся закрыть.", "l": "Пожертвования за последние 30 дней: {given} из {running} в месяц, необходимых для работы сайта. Без достаточной поддержки его придётся отключить.", "s": "Собрано {given} из {running} в месяц, необходимых для работы сайта.", "g": "Сохранить сайт онлайн", "h": "Скрыть на {days} дней"},
        sr: {"t": "Овај сајт ће можда морати да се угаси.", "l": "Прилози у последњих 30 дана: {given} од {running} месечно колико је потребно за одржавање сајта. Без довољне подршке, мораће да буде угашен.", "s": "Прикупљено је {given} од {running} месечно потребних да би остао онлајн.", "g": "Одржите га онлајн", "h": "Сакриј на {days} дана"},
        sv: {"t": "Den här webbplatsen kan behöva stängas ner.", "l": "Gåvor de senaste 30 dagarna: {given} av de {running} per månad som det kostar att hålla den igång. Utan tillräckligt stöd måste den tas offline.", "s": "{given} av de {running} per månad som behövs för att hålla den online har getts.", "g": "Håll den online", "h": "Dölj i {days} dagar"},
        sw: {"t": "Tovuti hii huenda ikalazimika kufungwa.", "l": "Michango katika siku 30 zilizopita: {given} kati ya {running} kwa mwezi inayogharimu kuiweka ikiendelea. Bila msaada wa kutosha, itabidi iondolewe mtandaoni.", "s": "{given} kati ya {running} kwa mwezi inayohitajika ili ibaki mtandaoni imetolewa.", "g": "Iweke mtandaoni", "h": "Ficha kwa siku {days}"},
        ta: {"t": "இந்தத் தளம் மூடப்பட வேண்டியிருக்கலாம்.", "l": "கடந்த 30 நாட்களில் கிடைத்த கொடைகள்: தளத்தை இயங்க வைக்க மாதம் தேவைப்படும் {running} இல் {given}. போதுமான உதவி இல்லையெனில், இது இணையத்திலிருந்து அகற்றப்பட வேண்டியிருக்கும்.", "s": "இணையத்தில் இருக்கத் தேவையான மாதம் {running} இல் {given} வழங்கப்பட்டுள்ளது.", "g": "இணையத்தில் வைத்திருங்கள்", "h": "{days} நாட்களுக்கு மறை"},
        th: {"t": "เว็บไซต์นี้อาจต้องปิดตัวลง", "l": "เงินสนับสนุนใน 30 วันที่ผ่านมา: {given} จาก {running} ต่อเดือนที่ต้องใช้เพื่อให้เว็บไซต์ดำเนินต่อไป หากได้รับการสนับสนุนไม่เพียงพอ เว็บไซต์จะต้องถูกปิดลง", "s": "ได้รับเงินสนับสนุน {given} จาก {running} ต่อเดือนที่จำเป็นเพื่อให้เว็บไซต์ออนไลน์ต่อไป", "g": "ช่วยให้เว็บไซต์ออนไลน์ต่อไป", "h": "ซ่อนเป็นเวลา {days} วัน"},
        tr: {"t": "Bu sitenin kapanması gerekebilir.", "l": "Son 30 gündeki bağışlar: {given}; sitenin çalışır durumda kalması için gereken aylık tutar {running}. Yeterli destek olmazsa, site çevrimdışına alınmak zorunda kalacak.", "s": "Çevrimiçi kalması için gereken aylık {running} tutarın {given} kadarı bağışlandı.", "g": "Çevrimiçi kalmasını sağlayın", "h": "{days} gün gizle"},
        uk: {"t": "Цей сайт, можливо, доведеться закрити.", "l": "Пожертвування за останні 30 днів: {given} із {running}, потрібних щомісяця для його роботи. Без достатньої підтримки його доведеться вимкнути.", "s": "Надано {given} із {running}, потрібних щомісяця, щоб він залишався онлайн.", "g": "Залишити онлайн", "h": "Сховати на {days} днів"},
        ur: {"t": "یہ سائٹ بند کرنی پڑ سکتی ہے۔", "l": "گزشتہ 30 دنوں میں عطیات: {given}، جبکہ اسے چلتا رکھنے کی ماہانہ لاگت {running} ہے۔ کافی مدد کے بغیر، اسے آف لائن کرنا پڑے گا۔", "s": "اسے آن لائن رکھنے کے لیے درکار ماہانہ {running} میں سے {given} دیا جا چکا ہے۔", "g": "اسے آن لائن رکھیں", "h": "{days} دنوں کے لیے چھپائیں"},
        vi: {"t": "Trang này có thể phải đóng cửa.", "l": "Quyên góp trong 30 ngày qua: {given} trong số {running} mỗi tháng cần để duy trì hoạt động. Nếu không đủ hỗ trợ, trang sẽ phải ngừng hoạt động.", "s": "Đã nhận được {given} trong số {running} mỗi tháng cần để duy trì trực tuyến.", "g": "Giữ trang trực tuyến", "h": "Ẩn trong {days} ngày"},
        yo: {"t": "Ojúlé yìí lè ní láti ti.", "l": "Àwọn ẹ̀bùn ní ọjọ́ 30 tí ó kọjá: {given} nínú {running} fún oṣù kan tí ó ná láti mú kí ó máa ṣiṣẹ́. Bí ìrànlọ́wọ́ kò bá tó, a ó ní láti mú un kúrò lórí íńtánẹ́ẹ̀tì.", "s": "{given} nínú {running} fún oṣù kan tí ó nílò láti wà lórí íńtánẹ́ẹ̀tì ni a ti fi fún un.", "g": "Jẹ́ kí ó wà lórí íńtánẹ́ẹ̀tì", "h": "Fi pamọ́ fún ọjọ́ {days}"},
        zh: {"t": "本网站可能不得不关闭。", "l": "过去30天收到的捐款：{given}，而维持网站运行每月需{running}。若没有足够的帮助，网站将不得不下线。", "s": "维持网站在线每月所需的{running}中，已收到{given}。", "g": "让网站保持在线", "h": "隐藏{days}天"}
    };
    var RTL = ['ar', 'fa', 'he', 'ur'];

    if (window.rbtFundingNotice) return;  // loaded twice
    window.rbtFundingNotice = true;
    if (/\/support\/?$/.test(location.pathname)) return;
    try {
        var until = Number(localStorage.getItem(KEY));
        if (until && Date.now() < until) return;
    } catch (e) { /* private mode: show it */ }

    function supportUrl() {
        var lang = (document.documentElement.getAttribute('lang') || 'en').toLowerCase().split('-')[0];
        return 'https://www.realbible.tech/' + (LANGS.indexOf(lang) >= 0 ? lang + '/' : '') + 'support/';
    }
    // A close or a click, counted (no cookies, nothing identifying): text/plain, so no CORS preflight.
    function report(action) {
        var body = JSON.stringify({ action: action, site: /(^|\.)read\.realbible\.tech$/.test(location.hostname) ? 'reader' : 'www',
            path: location.pathname.slice(0, 200), lang: (document.documentElement.getAttribute('lang') || '').slice(0, 10) });
        try {
            if (navigator.sendBeacon && navigator.sendBeacon(EVENTS, new Blob([body], { type: 'text/plain' }))) return;
            fetch(EVENTS, { method: 'POST', body: body, mode: 'no-cors', keepalive: true, credentials: 'omit' });
        } catch (e) { /* not counted */ }
    }
    function money(n) { return '$' + Math.round(n).toLocaleString('en-US'); }

    var CSS =
        '.rbt-fn{box-sizing:border-box;background:#1f1a14;color:#efe6d8;font:14px/1.45 Inter,-apple-system,"Segoe UI",sans-serif;' +
        'border-bottom:2px solid #b78550;position:relative;z-index:2;text-align:left}' +
        '.rbt-fn *{box-sizing:border-box}' +
        '.rbt-fn__in{max-width:1180px;margin:0 auto;padding:10px 48px 10px 20px;display:flex;align-items:center;gap:10px 18px;flex-wrap:wrap}' +
        /* !important: page styles (WordPress article paragraphs) must not restyle the strip's text */
        '.rbt-fn p.rbt-fn__text{margin:0!important;padding:0!important;flex:1 1 420px;color:#efe6d8!important;' +
        'font:inherit!important;letter-spacing:normal!important;text-align:left!important}' +
        '.rbt-fn p.rbt-fn__text span{color:inherit!important;font:inherit!important}' +
        '.rbt-fn p.rbt-fn__text strong{color:#fff!important;font-weight:600!important;font-family:inherit!important}' +
        '.rbt-fn__nums{white-space:nowrap}' +
        '.rbt-fn__meter{display:block;flex:0 0 120px;height:6px;border-radius:3px;background:rgba(239,230,216,.18);overflow:hidden}' +
        '.rbt-fn__meter span{display:block;height:100%;background:#d19a5b;border-radius:3px}' +
        '.rbt-fn a.rbt-fn__go{flex:0 0 auto;display:inline-block;padding:7px 14px;border-radius:999px;background:#b78550;color:#fff;' +
        'font-weight:600;font-size:13px;text-decoration:none;white-space:nowrap}' +
        '.rbt-fn a.rbt-fn__go:hover,.rbt-fn a.rbt-fn__go:focus-visible{background:#9c6d3d;color:#fff}' +
        '.rbt-fn__x{position:absolute;top:50%;right:12px;transform:translateY(-50%);width:30px;height:30px;border:0;border-radius:50%;' +
        'background:transparent;color:#cdbfa9;font:20px/30px Inter,sans-serif;cursor:pointer;padding:0}' +
        '.rbt-fn__x:hover,.rbt-fn__x:focus-visible{background:rgba(239,230,216,.12);color:#fff}' +
        /* inside a WordPress page's content column, under its fixed nav */
        '.rbt-fn--inset{border:0;border-radius:12px;margin:0 0 2rem;border-left:3px solid #b78550}' +
        '.rbt-fn--inset .rbt-fn__in{padding:12px 46px 12px 16px}' +
        '.rbt-fn__short{display:none}' +
        /* right-to-left languages: text from the right, close button on the left */
        '.rbt-fn[dir=rtl] p.rbt-fn__text{text-align:right!important}' +
        '.rbt-fn[dir=rtl] .rbt-fn__in{padding:10px 20px 10px 48px}.rbt-fn--inset[dir=rtl] .rbt-fn__in{padding:12px 16px 12px 46px}' +
        '.rbt-fn[dir=rtl] .rbt-fn__x{right:auto;left:12px}.rbt-fn--inset[dir=rtl]{border-left:0;border-right:3px solid #b78550}' +
        /* phones: the short wording, then the meter beside the button */
        '@media (max-width:600px){.rbt-fn{font-size:13px;line-height:1.4}.rbt-fn__in{padding:9px 44px 10px 14px;gap:8px 12px}' +
        '.rbt-fn__text{flex-basis:100%}.rbt-fn__long{display:none}.rbt-fn__short{display:inline}' +
        '.rbt-fn__meter{flex:1 1 auto}.rbt-fn a.rbt-fn__go{padding:6px 12px;font-size:12.5px}.rbt-fn__x{top:6px;transform:none}}' +
        '@media print{.rbt-fn{display:none}}';

    function pageLang() {
        return (document.documentElement.getAttribute('lang') || 'en').toLowerCase().split('-')[0];
    }
    function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
    // A translated sentence with its {placeholders} filled in (numbers in bold).
    function fill(s, given) {
        return esc(s).replace(/\{given\}/g, '<strong><bdi>' + money(given) + '</bdi></strong>')
            .replace(/\{running\}/g, '<strong><bdi>' + money(RUNNING) + '</bdi></strong>').replace(/\{days\}/g, String(QUIET_DAYS));
    }

    function build(given) {
        var style = document.createElement('style');
        style.textContent = CSS;
        document.head.appendChild(style);

        var el = document.createElement('aside');
        el.className = 'rbt-fn';
        el.setAttribute('role', 'region');
        el.setAttribute('aria-label', 'Funding');
        var lang = I18N[pageLang()] ? pageLang() : 'en';
        var T = I18N[lang];
        el.setAttribute('lang', lang);
        el.setAttribute('dir', RTL.indexOf(lang) >= 0 ? 'rtl' : 'ltr');
        var pct = Math.max(2, Math.min(100, 100 * given / RUNNING));
        el.innerHTML =
            '<div class="rbt-fn__in">' +
              '<p class="rbt-fn__text"><strong>' + esc(T.t) + '</strong> ' +
                '<span class="rbt-fn__long">' + fill(T.l, given) + '</span>' +
                '<span class="rbt-fn__short">' + fill(T.s, given) + '</span></p>' +
              '<span class="rbt-fn__meter" aria-hidden="true"><span style="width:' + pct.toFixed(1) + '%"></span></span>' +
              '<a class="rbt-fn__go" href="' + supportUrl() + '">' + esc(T.g) + '</a>' +
            '</div>' +
            '<button type="button" class="rbt-fn__x" aria-label="' + fill(T.h, given) + '" title="' + fill(T.h, given) + '">&times;</button>';
        el.querySelector('.rbt-fn__x').addEventListener('click', function () {
            try { localStorage.setItem(KEY, String(Date.now() + QUIET_DAYS * 864e5)); } catch (e) { /* private mode */ }
            report('closed');
            el.remove();
            if (ro) ro.disconnect();
        });
        el.querySelector('.rbt-fn__go').addEventListener('click', function () { report('clicked'); });
        return el;
    }

    var ro = null;
    function place(el) {
        // WordPress pages: first thing in the content column, which already clears the fixed nav.
        var column = document.querySelector('.sanctum-wp-content');
        if (column) {
            el.classList.add('rbt-fn--inset');
            column.insertBefore(el, column.firstChild);
            return;
        }
        // The reader (sticky header) and the front page: top of the page, scrolling away. The
        // front page's nav (and the WordPress nav on pages without the column) is fixed over the
        // top, so the strip starts below it.
        document.body.insertBefore(el, document.body.firstChild);
        var nav = document.querySelector('.sanctum-nav, .sanctum-wp-nav');
        if (nav && getComputedStyle(nav).position === 'fixed') {
            var fit = function () { el.style.marginTop = nav.offsetHeight + 'px'; };
            fit();
            if (window.ResizeObserver) { ro = new ResizeObserver(fit); ro.observe(nav); }
        }
    }

    function start() {
        fetch(API, { credentials: 'omit' })
            .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
            .then(function (data) {
                var given = parseFloat(data && data.total_usd);
                if (!isFinite(given) || given < 0 || given >= RUNNING) return;
                place(build(given));
            })
            .catch(function () { /* no figure, no notice */ });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
