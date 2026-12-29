from django import template

register = template.Library()

@register.filter(name='get_range') 
def get_range(number):
    return range(1, number + 1)

@register.filter(name='get_item')
def get_item(dictionary, key):
    """Get an item from a dictionary"""
    if dictionary and key:
        return dictionary.get(key)
    return None

@register.filter(name='literal_standin')
def literal_standin(chapter_html):
    """'all', 'some' or '': how much of a Genesis chapter shows the Hebrew literal because the
    word-for-word text is not written yet (chapter_handlers wraps each such verse)."""
    standing_in = (chapter_html or '').count('class="rbt-wfw-literal"')
    if not standing_in:
        return ''
    return 'all' if standing_in >= chapter_html.count('class="verse_ref"') else 'some'


from search.seo_utils import book_to_slug
from django.urls import reverse

@register.filter(name='get_book_slug')
def get_book_slug_filter(book_name):
    return book_to_slug(book_name) or str(book_name).lower().replace(' ', '-')

@register.simple_tag
def generate_seo_link(lang_code, book_name, chapter_num, verse_num=None):
    slug = get_book_slug_filter(book_name)
    if verse_num:
        if lang_code and lang_code != 'en':
            try:
                return reverse('verse_seo_view_lang', kwargs={'lang_code': lang_code, 'book_slug': slug, 'chapter': chapter_num, 'verse': str(verse_num)})
            except Exception:
                return f'?book={book_name}&chapter={chapter_num}&verse={verse_num}'
        try:
            return reverse('verse_seo_view', kwargs={'book_slug': slug, 'chapter': chapter_num, 'verse': str(verse_num)})
        except Exception:
            return f'?book={book_name}&chapter={chapter_num}&verse={verse_num}'
    else:
        if lang_code and lang_code != 'en':
            try:
                return reverse('chapter_seo_view_lang', kwargs={'lang_code': lang_code, 'book_slug': slug, 'chapter': chapter_num})
            except Exception:
                return f'?book={book_name}&chapter={chapter_num}'
        try:
            return reverse('chapter_seo_view', kwargs={'book_slug': slug, 'chapter': chapter_num})
        except Exception:
            return f'?book={book_name}&chapter={chapter_num}'


@register.simple_tag
def static_version(*static_paths):
    """Cache-busting token for unhashed static files: the newest mtime among them.
    Usage: {% static_version 'reader-dock.js' 'reader-dock.css' %}"""
    import os
    from django.contrib.staticfiles import finders
    mtimes = []
    for static_path in static_paths:
        path = finders.find(static_path)
        try:
            if path:
                mtimes.append(int(os.path.getmtime(path)))
        except OSError:
            pass
    return str(max(mtimes)) if mtimes else ''
