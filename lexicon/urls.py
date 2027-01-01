from django.urls import path

from . import greek, views

urlpatterns = [
    path('', views.lexicon_root_redirect, name='lexicon_root'),
    path('search/', views.lexicon_search_both, name='lexicon_search_both'),
    path('hebrew/', views.lexicon_index, name='lexicon_index'),
    path('hebrew/search/', views.lexicon_search, name='lexicon_search'),
    path('greek/', greek.greek_index, name='lexicon_greek_index'),
    path('greek/search/', greek.greek_search, name='lexicon_greek_search'),
    path('greek/<str:strongs>/', greek.greek_word, name='lexicon_greek_word'),
    path('hebrew/<str:strongs>/', views.lexicon_word_detail, name='lexicon_word_detail'),
]
