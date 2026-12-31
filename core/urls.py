from django.urls import path
from django.views.generic import RedirectView
from . import proposal_views, views

app_name = 'core'

urlpatterns = [
    path('', views.home, name='home'),

    # Old URLs Google still requests (Search Console 404s, Oct 2026) -> 301 to the live pages.
    path('index.php', RedirectView.as_view(url='/', permanent=True)),
    path('locations/washington-condo-association-accounting/vancouver-condo-association-accounting/',
         RedirectView.as_view(url='/locations/washington/', permanent=True)),
    path('locations/texas-condo-association-accounting/',
         RedirectView.as_view(url='/locations/texas/', permanent=True)),
    
    # State location pages
    path('locations/<str:location_name>/', views.location_detail, {'location_type': 'state'}, name='state_detail'),
    
    # City location pages
    path('locations/<str:state_name>/<str:location_name>/', views.location_detail, {'location_type': 'city'}, name='city_detail'),
    
    # Financial Management page
    path('condo-financial-management/', views.financial_management, name='financial_management'),
    
    # About page
    path('about/', views.about, name='about'),

    # Machine-readable site summary for AI assistants (llmstxt.org)
    path('llms.txt', views.llms_txt, name='llms_txt'),
    
    # HOA Taxes page
    path('hoa-taxes/', views.hoa_taxes, name='hoa_taxes'),

    # One page per state: what the state wants from an association that files 1120-H
    path('hoa-taxes/<slug:state_slug>/', views.hoa_taxes_state, name='hoa_taxes_state'),

    # HOA management company landing page (Google Ads)
    path('hoa-management-company/', views.hoa_management_company, name='hoa_management_company'),

    # Washington self-managed condo postcard campaign landing page
    path('wa-condo/', views.wa_condo, name='wa_condo'),

    # Contact page
    path('contact/', views.contact, name='contact'),

    # Instant quote: live price estimate, then a saved quote request
    path('quote/', views.quote, name='quote'),
    path('quote/sent/<str:token>/', views.quote_sent, name='quote_sent'),

    # Instant tax proposal, and the proposal page that both it and /quote/ lead to
    path('tax-proposal/', proposal_views.tax_proposal, name='tax_proposal'),
    path('proposal/<slug:kind>/<str:token>/', proposal_views.proposal, name='proposal'),
    path('proposal/<slug:kind>/<str:token>/reply/', proposal_views.proposal_reply, name='proposal_reply'),

    # Legal pages
    path('privacy-policy/', views.privacy_policy, name='privacy_policy'),
    path('terms-of-service/', views.terms_of_service, name='terms_of_service'),
]