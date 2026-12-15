#!/usr/bin/env python3
"""
Gerador e catálogo de prompts realistas para expandir Card 1 (`constants/content.ts`)
para os 3 novos idiomas do Voklara: Árabe (Dubai), Chinês (Pequim) e Russo (Moscou).

Segurança anti-gasto acidental:
  - Por padrão roda em `--dry-run` (custo $0,00).
  - Chamadas pagas à API oficial só acontecem com `--executar` explícito,
    depois que os lotes de tradução `2066..6080` estiverem 100% concluídos.
  - Fluxo gratuito alternativo: `--export-prompts` gera o catálogo completo com todos
    os 135 prompts prontos para copiar/colar manualmente no Google Labs Flow / ImageFX.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import requests

try:
    from PIL import Image  # type: ignore
except ImportError:  # pragma: no cover - fallback validado em testes
    Image = None

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
ICONS_DIR = ROOT_DIR / "assets" / "icons"
DEFAULT_DOC_PATH = (
    ROOT_DIR
    / "documentation"
    / "07_cronograma_curto_medio_longo_prazo"
    / "02_medio_prazo"
    / "02_PLANO_135_IMAGENS_E_EXPANSAO_CONTENT_TS.md"
)
ENV_PATH = BASE_DIR / ".env"

NANOGPT_IMAGE_ENDPOINT = "https://nano-gpt.com/api/v1/images"
NANOGPT_MODELS_ENDPOINT = "https://nano-gpt.com/api/v1/image-models?detailed=true"
GOOGLE_IMAGEN_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:predict"
)

DEFAULT_NANOGPT_MODEL = "seedream-v4"
DEFAULT_GOOGLE_MODEL = "imagen-3.0-generate-002"
MAX_IMAGE_SIDE_PX = 1080
TARGET_MAX_BYTES = 150 * 1024

ANTI_DISTORTION_SUFFIX = (
    "Candid authentic 35mm DSLR documentary photograph, 50mm lens f/2.8, "
    "natural realistic lighting and skin texture, relaxed natural hand anatomy, "
    "shallow depth of field background with soft bokeh so distant shop signs stay "
    "naturally blurred without illegible gibberish text, photorealistic editorial style, "
    "no 3D CGI plastic look, no warped geometry, no extra limbs or distorted faces."
)


@dataclass(frozen=True)
class IdiomaAlvo:
    """Configuração cultural e de pastas de cada um dos 3 novos idiomas."""

    codigo: str
    nome_pt: str
    pasta_icons: str
    cidade_slug: str
    cidade_en: str
    ambiente_en: str
    prefixo_id: str


IDIOMAS_ALVO: Dict[str, IdiomaAlvo] = {
    "ar": IdiomaAlvo(
        codigo="ar",
        nome_pt="Árabe (Dubai)",
        pasta_icons="arabe-dubai",
        cidade_slug="dubai",
        cidade_en="Dubai, UAE",
        ambiente_en=(
            "modern cosmopolitan Dubai setting, warm sunlight, contemporary Gulf and "
            "international architecture"
        ),
        prefixo_id="ar",
    ),
    "zh": IdiomaAlvo(
        codigo="zh",
        nome_pt="Chinês (Pequim)",
        pasta_icons="chines-pequim",
        cidade_slug="beijing",
        cidade_en="Beijing, China",
        ambiente_en=(
            "modern everyday Beijing setting around Chaoyang or Haidian district, "
            "authentic urban Chinese atmosphere"
        ),
        prefixo_id="zh",
    ),
    "ru": IdiomaAlvo(
        codigo="ru",
        nome_pt="Russo (Moscou)",
        pasta_icons="russia-moskva",
        cidade_slug="moscow",
        cidade_en="Moscow, Russia",
        ambiente_en=(
            "modern everyday Moscow setting in crisp natural daylight, refined "
            "contemporary Russian urban style"
        ),
        prefixo_id="ru",
    ),
}


@dataclass(frozen=True)
class CenaBase:
    """Definição canônica de 1 dos 45 assets únicos espelhados de `constants/content.ts` ('en')."""

    numero: int
    slug_en: str
    tipo: str
    titulo_pt: str
    i18n_key: str
    subpath_en: str
    subpath_template: str
    cena_base_en: str
    detalhes_culturais: Dict[str, str]
    shared_note: str = ""


# Todas as 45 imagens únicas espelhadas 1-a-1 da estrutura de `'en'` em `constants/content.ts`.
CENAS_BASE: Tuple[CenaBase, ...] = (
    CenaBase(
        numero=1,
        slug_en="barber",
        tipo="category+scenario",
        shared_note="Compartilhada: categoria `barber` + cenário `haircut`",
        titulo_pt="Barbeiro / Corte de Cabelo",
        i18n_key="categories.barber / scenarios.haircut",
        subpath_en="barbeiro/barber_in_newyork.jpg",
        subpath_template="barbeiro/barber-in-{city}",
        cena_base_en=(
            "Inside a welcoming modern men's barbershop, friendly local barber trimming "
            "a customer's beard and hair beside warm mirror lights, medium shot"
        ),
        detalhes_culturais={
            "ar": "upscale contemporary men's grooming salon in Dubai Marina, Emirati client chatting naturally with an attentive Arab barber in crisp black apron",
            "zh": "clean minimalist men's barbershop in Beijing Sanlitun, stylish Chinese barber using scissors neatly while client sits comfortably in leather chair",
            "ru": "warm modern barbershop near Tverskaya in Moscow, bearded Russian barber smiling calmly while consulting a young male client in wool sweater",
        },
    ),
    CenaBase(
        numero=2,
        slug_en="shopping",
        tipo="category",
        titulo_pt="Categoria: Compras",
        i18n_key="categories.shopping",
        subpath_en="compras/shopping.jpg",
        subpath_template="compras/shopping",
        cena_base_en=(
            "Editorial lifestyle shot of young adult carrying stylish boutique shopping bags "
            "walking along an elegant sunlit urban retail promenade, happy everyday mood"
        ),
        detalhes_culturais={
            "ar": "modern indoor luxury atrium promenade in Dubai Downtown with warm limestone arches, sunlit skylight ceiling and greenery",
            "zh": "vibrant pedestrian shopping street in Beijing Wangfujing during clear golden afternoon with trees and contemporary glass storefronts",
            "ru": "bright historic glass-vaulted shopping arcade gallery in central Moscow during afternoon light, pedestrians in smart autumn coats",
        },
    ),
    CenaBase(
        numero=3,
        slug_en="shopping-mall",
        tipo="scenario",
        titulo_pt="Compras no Shopping / Loja de Roupas",
        i18n_key="scenarios.mall",
        subpath_en="compras/fazendo-compras-no-shopping/newyork_shopping.jpg",
        subpath_template="compras/fazendo-compras-no-shopping/{city}-shopping",
        cena_base_en=(
            "Friendly boutique sales associate holding folded linen garments showing size options "
            "to a shopper inside a well-lit contemporary clothing store"
        ),
        detalhes_culturais={
            "ar": "bright contemporary fashion boutique in a Dubai mall, Arab saleswoman in smart neutral blazer assisting a customer near neatly hung shirts",
            "zh": "minimalist modern apparel shop in a Beijing shopping center, friendly Chinese salesperson recommending a jacket to a young shopper",
            "ru": "tidy modern clothing boutique in a Moscow mall, polite Russian saleswoman holding clothing hangers near warm wooden shelves",
        },
    ),
    CenaBase(
        numero=4,
        slug_en="shopping-supermarket",
        tipo="scenario",
        titulo_pt="Compras no Supermercado",
        i18n_key="scenarios.supermarket",
        subpath_en="compras/fazendo-compras-no-supermercado/shopping_at_the_supermarket_newyork.jpg",
        subpath_template="compras/fazendo-compras-no-supermercado/shopping-at-the-supermarket-{city}",
        cena_base_en=(
            "Everyday grocery store checkout counter scene, smiling supermarket cashier scanning "
            "fresh vegetables and groceries while customer holds a reusable shopping bag"
        ),
        detalhes_culturais={
            "ar": "clean bright modern Dubai supermarket checkout lane with fresh dates, produce, and smiling cashier in neat uniform polo",
            "zh": "modern bright urban supermarket in Beijing with fresh greens, fruits, and Chinese cashier scanning groceries calmly",
            "ru": "contemporary Moscow grocery store checkout counter with fresh bakery bread, dairy, and friendly Russian cashier scanning items",
        },
    ),
    CenaBase(
        numero=5,
        slug_en="shopping-appliances",
        tipo="scenario",
        titulo_pt="Loja de Móveis e Eletrodomésticos",
        i18n_key="scenarios.appliances",
        subpath_en="compras/lojas-de-moveis-e-eletrodomesticos/buying_appliances_in_newyork.jpg",
        subpath_template="compras/lojas-de-moveis-e-eletrodomesticos/buying-appliances-in-{city}",
        cena_base_en=(
            "Customer talking with a knowledgeable home appliance showroom specialist next to "
            "stainless steel espresso makers and modern kitchen appliances"
        ),
        detalhes_culturais={
            "ar": "spacious modern electronics showroom in Dubai, helpful store specialist demonstrating a sleek coffee machine to a customer",
            "zh": "sleek modern home appliance and smart electronics store in Beijing, attentive Chinese specialist showing kitchen gadgets",
            "ru": "bright contemporary household appliance showroom in Moscow, friendly Russian consultant gesturing politely toward a modern fridge display",
        },
    ),
    CenaBase(
        numero=6,
        slug_en="job-interview",
        tipo="category+scenario",
        shared_note="Compartilhada: categoria `job_interview` + cenário `job_interview`",
        titulo_pt="Entrevista de Emprego",
        i18n_key="categories.job_interview / scenarios.job_interview",
        subpath_en="entrevista-de-emprego/newyork_job_interview.jpg",
        subpath_template="entrevista-de-emprego/{city}-job-interview",
        cena_base_en=(
            "Professional tech recruiter interviewing an applicant across a bright glass-walled "
            "conference table with resume notebook and closed laptop, candid natural posture"
        ),
        detalhes_culturais={
            "ar": "glass office meeting room overlooking modern Dubai towers in soft daylight bokeh, hiring manager discussing printed portfolio with candidate",
            "zh": "bright modern tech office meeting room in Beijing Zhongguancun, Chinese recruiter listening attentively to a smiling applicant",
            "ru": "contemporary business center conference room overlooking Moscow skyline softly blurred, Russian HR specialist reviewing documents with candidate",
        },
    ),
    CenaBase(
        numero=7,
        slug_en="finance",
        tipo="category+scenario",
        shared_note="Compartilhada: categoria `finance` + cenário `bank_services`",
        titulo_pt="Finanças e Serviços Bancários",
        i18n_key="categories.finance / scenarios.bank_services",
        subpath_en="financas-e-servicos-bancarios/servicos-bancarios/banking_services_in_newyork.jpg",
        subpath_template="financas-e-servicos-bancarios/servicos-bancarios/banking-services-in-{city}",
        cena_base_en=(
            "Polite bank relationship manager seated at a clean glass advisory desk explaining "
            "account documents to a client in a bright modern bank branch"
        ),
        detalhes_culturais={
            "ar": "calm modern glass-and-marble bank advisory lounge in DIFC Dubai, friendly bank manager speaking with client over folder",
            "zh": "modern bright commercial bank advisory desk in Beijing Financial Street, polite Chinese advisor assisting client with account folder",
            "ru": "contemporary Moscow bank advisory office with warm wood and glass partitions, professional Russian advisor consulting a customer",
        },
    ),
    CenaBase(
        numero=8,
        slug_en="food",
        tipo="category",
        titulo_pt="Categoria: Gastronomia / Food & Drink",
        i18n_key="categories.food",
        subpath_en="food-e-drink/fastfood.jpg",
        subpath_template="food-e-drink/fastfood",
        cena_base_en=(
            "Inviting tabletop spread of authentic local casual street food dishes, fresh herbs, "
            "warm bread and iced beverages on a sunlit wooden dining table, eye-level perspective"
        ),
        detalhes_culturais={
            "ar": "fresh Dubai casual dining table with grilled flatbread, shawarma wrap, hummus, mint lemonade and vibrant Mediterranean herbs",
            "zh": "casual authentic Beijing eatery table with freshly steamed dumplings, hand-pulled noodle bowl, chili oil and jasmine tea",
            "ru": "cozy Moscow casual bistro table with golden baked pirozhki, fresh herb salad, warm berry mors drink and ceramic plates",
        },
    ),
    CenaBase(
        numero=9,
        slug_en="food-cafe",
        tipo="scenario",
        titulo_pt="Cafeteria / Coffee Shop",
        i18n_key="scenarios.cafe",
        subpath_en="food-e-drink/cafeteria/newyork_cafe.jpg",
        subpath_template="food-e-drink/cafeteria/{city}-cafe",
        cena_base_en=(
            "Artisan coffee house interior, warm espresso bar counter with friendly barista "
            "preparing pour-over or latte beside ceramic cups and pastries"
        ),
        detalhes_culturais={
            "ar": "sunny specialty coffee house in Dubai Jumeirah with warm sandstone walls, barista serving aromatic cardamom coffee and latte",
            "zh": "cozy indie specialty cafe in a quiet Beijing hutong courtyard, young Chinese barista pouring steamed milk behind wooden bar",
            "ru": "warm inviting specialty coffee shop in central Moscow with soft morning light through frosted window, smiling Russian barista at espresso machine",
        },
    ),
    CenaBase(
        numero=10,
        slug_en="food-burger",
        tipo="scenario",
        titulo_pt="Hamburgueria / Burger Joint",
        i18n_key="scenarios.burger",
        subpath_en="food-e-drink/hamburgueria/newyork_burger_joint.jpg",
        subpath_template="food-e-drink/hamburgueria/{city}-burger-joint",
        cena_base_en=(
            "Lively modern craft burger bistro counter, smiling server in clean apron handing over "
            "a tray with freshly grilled burger, crispy fries and cold soda"
        ),
        detalhes_culturais={
            "ar": "bright urban gourmet halal burger counter in Dubai City Walk, warm tiles, upbeat staff handing freshly prepared burger basket",
            "zh": "trendy contemporary gourmet burger shop in Beijing Chaoyang, friendly cashier serving fresh burger combo on stainless tray",
            "ru": "modern brick-and-oak craft burger bistro in Moscow, cheerful bartender-server placing gourmet burger tray on counter",
        },
    ),
    CenaBase(
        numero=11,
        slug_en="food-restaurant",
        tipo="scenario",
        titulo_pt="Restaurante",
        i18n_key="scenarios.restaurant",
        subpath_en="food-e-drink/restaurante/newyork_restaurant.jpg",
        subpath_template="food-e-drink/restaurante/{city}-restaurant",
        cena_base_en=(
            "Warm ambient sit-down evening restaurant, attentive waiter/waitress holding a clean "
            "leather menu standing politely beside a candlelit table for one"
        ),
        detalhes_culturais={
            "ar": "elegant contemporary Middle Eastern restaurant in Dubai with warm brass lanterns softly glowing, welcoming server presenting menu",
            "zh": "refined modern Chinese dining room in Beijing with warm wood screens and ceramic teapot, smiling waitress presenting menu",
            "ru": "charming modern Russian bistro restaurant in Moscow with crisp white tablecloth and warm tungsten lamps, attentive waiter holding menu",
        },
    ),
    CenaBase(
        numero=12,
        slug_en="entertainment",
        tipo="category",
        titulo_pt="Categoria: Lazer e Entretenimento",
        i18n_key="categories.entertainment",
        subpath_en="lazer-e-entretenimento/leisure-and-entertainment.jpg",
        subpath_template="lazer-e-entretenimento/leisure-and-entertainment",
        cena_base_en=(
            "Vibrant golden hour urban leisure district, friends walking past theater marquee lights "
            "and outdoor city fountain plaza enjoying a weekend evening"
        ),
        detalhes_culturais={
            "ar": "evening waterfront leisure promenade in Dubai with warm palm uplighting, calm water reflections and blurred tower lights",
            "zh": "lively modern cultural plaza in Beijing at dusk with warm architectural lighting and relaxed evening strollers",
            "ru": "scenic twilight cultural boulevard near Gorky Park / Bolshoi area in Moscow with warm streetlamps and relaxed pedestrians",
        },
    ),
    CenaBase(
        numero=13,
        slug_en="entertainment-cinema",
        tipo="scenario",
        titulo_pt="Cinema / Bilheteria",
        i18n_key="scenarios.cinema",
        subpath_en="lazer-e-entretenimento/cinema/at_the_cinema_in_newyork.jpg",
        subpath_template="lazer-e-entretenimento/cinema/at-the-cinema-in-{city}",
        cena_base_en=(
            "Warm cinematic multiplex lobby box-office counter, smiling attendant standing ready to "
            "issue movie tickets near soft popcorn stand lighting in background bokeh"
        ),
        detalhes_culturais={
            "ar": "sleek modern multiplex cinema lobby in Dubai with warm gold ambient cove lighting and polite attendant at ticket counter",
            "zh": "bright contemporary IMAX-style cinema hall foyer in Beijing with sleek digital lighting and friendly Chinese ticket attendant",
            "ru": "stylish contemporary Moscow cinema lobby with warm velvet acoustic panels and friendly Russian ticket clerk",
        },
    ),
    CenaBase(
        numero=14,
        slug_en="entertainment-basketball",
        tipo="scenario",
        titulo_pt="Ingressos de Basquete / Arena Esportiva",
        i18n_key="scenarios.basketball",
        subpath_en="lazer-e-entretenimento/comprando-ingressos-para-o-basketball/basketball-games-in-new-york.jpg",
        subpath_template="lazer-e-entretenimento/comprando-ingressos-para-o-basketball/basketball-games-in-{city}",
        cena_base_en=(
            "Atmospheric indoor basketball arena before tip-off, warm hardwood court glowing under "
            "overhead stadium spotlights with cheering spectators softly blurred in stands"
        ),
        detalhes_culturais={
            "ar": "modern air-conditioned indoor basketball arena in Dubai before game night, bright hardwood floor and modern glass concourse",
            "zh": "energetic indoor basketball stadium in Beijing before evening match, bright hardwood court and fans filling arena seats",
            "ru": "bright indoor basketball arena in Moscow on game night, polished wooden court and excited local fans blurred in background",
        },
    ),
    CenaBase(
        numero=15,
        slug_en="entertainment-zoo",
        tipo="scenario",
        titulo_pt="Zoológico",
        i18n_key="scenarios.zoo",
        subpath_en="lazer-e-entretenimento/indo-para-o-zoologico/at_the_zoo_in_new_york.jpg",
        subpath_template="lazer-e-entretenimento/indo-para-o-zoologico/at-the-zoo-in-{city}",
        cena_base_en=(
            "Sunlit botanical zoological park walkway and ticket gate, cheerful park attendant "
            "greeting visitors near lush trees and natural wildlife enclosure background"
        ),
        detalhes_culturais={
            "ar": "sunlit landscaped safari wildlife park entrance in Dubai with acacia palms, limestone gate and friendly guide smiling outdoors",
            "zh": "lush green morning walkway inside Beijing Zoo near bamboo grove and stone bridge, cheerful attendant welcoming visitors",
            "ru": "sunny leafy courtyard near historic brick arch inside Moscow Zoo during crisp late spring, friendly guide holding park map",
        },
    ),
    CenaBase(
        numero=16,
        slug_en="entertainment-park",
        tipo="scenario",
        titulo_pt="Parque de Diversões",
        i18n_key="scenarios.park",
        subpath_en="lazer-e-entretenimento/parques-de-diversoes/amusement_parks_in_newyork.jpg",
        subpath_template="lazer-e-entretenimento/parques-de-diversoes/amusement-parks-in-{city}",
        cena_base_en=(
            "Joyful amusement theme park walkway at golden sunset with glowing Ferris wheel "
            "blurred in sky background and friendly staff greeting visitors at entrance booth"
        ),
        detalhes_culturais={
            "ar": "colorful twilight theme park promenade in Dubai with ornate lit Ferris wheel and warm festival lanterns softly blurred",
            "zh": "bright colorful theme park plaza in Beijing with roller coaster loops and Ferris wheel glowing under clear blue afternoon sky",
            "ru": "cheerful modern amusement park promenade in Moscow at golden hour with tall lit Ferris wheel rising above treetops",
        },
    ),
    CenaBase(
        numero=17,
        slug_en="taxi",
        tipo="category+scenario",
        shared_note="Compartilhada: categoria `taxi` + cenário `taxi_ride`",
        titulo_pt="Pegando Táxi",
        i18n_key="categories.taxi / scenarios.taxi_ride",
        subpath_en="pegando-taxi/newyork_taxi.jpg",
        subpath_template="pegando-taxi/{city}-taxi",
        cena_base_en=(
            "Street-level candid view of an open passenger taxi door on a clean city avenue, "
            "friendly taxi driver glancing back warmly from driver's seat ready to depart"
        ),
        detalhes_culturais={
            "ar": "cream-beige Dubai city taxi sedan with red roof accent parked beside sunny palm boulevard, polite taxi driver smiling inside cab",
            "zh": "iconic teal-and-gold Beijing city taxi parked neatly on broad tree-lined avenue, friendly Chinese cab driver turning warmly",
            "ru": "clean yellow Moscow city taxi parked along a wide paved Moscow street in soft daylight, friendly driver looking back politely",
        },
    ),
    CenaBase(
        numero=18,
        slug_en="health",
        tipo="category",
        titulo_pt="Categoria: Saúde e Medicina",
        i18n_key="categories.health",
        subpath_en="saude-e-medicina/health-and-medicine.jpg",
        subpath_template="saude-e-medicina/health-and-medicine",
        cena_base_en=(
            "Clean bright modern medical clinic reception hall, calm daylight streaming across "
            "sterile white countertops, subtle green plants and welcoming healthcare ambiance"
        ),
        detalhes_culturais={
            "ar": "ultra-clean sunlit private medical center lobby in Dubai Healthcare City with soft sand stone and glass atrium",
            "zh": "bright calm contemporary clinic reception lounge in Beijing with soft wood accents and neat waiting area",
            "ru": "clean warm modern private medical clinic hall in Moscow with soft daylight and calm minimalist reception desk",
        },
    ),
    CenaBase(
        numero=19,
        slug_en="health-dentist",
        tipo="scenario",
        titulo_pt="Consulta com Dentista",
        i18n_key="scenarios.dentist",
        subpath_en="saude-e-medicina/consulta-com-dentista/scheduling-appointment-with-dentist.jpg",
        subpath_template="saude-e-medicina/consulta-com-dentista/scheduling-appointment-with-dentist-{city}",
        cena_base_en=(
            "Friendly dental clinic receptionist standing at a bright clean desk with appointment "
            "tablet, modern dental chair room softly blurred through frosted glass behind"
        ),
        detalhes_culturais={
            "ar": "modern high-tech dental clinic reception in Dubai, smiling receptionist in smart scrubs checking appointment tablet",
            "zh": "clean bright modern dental clinic desk in Beijing, polite Chinese receptionist greeting patient warmly",
            "ru": "spotless contemporary dental clinic reception in Moscow, friendly Russian coordinator smiling across white stone counter",
        },
    ),
    CenaBase(
        numero=20,
        slug_en="health-doctor",
        tipo="scenario",
        titulo_pt="Consulta Médica",
        i18n_key="scenarios.doctor",
        subpath_en="saude-e-medicina/consulta-medica/newyork_doctor.jpg",
        subpath_template="saude-e-medicina/consulta-medica/{city}-doctor",
        cena_base_en=(
            "Reassuring general practitioner doctor in crisp white coat with stethoscope seated "
            "in a bright sunny consultation office listening empathetically to a patient"
        ),
        detalhes_culturais={
            "ar": "experienced friendly Arab physician in crisp white coat inside a modern sunlit Dubai clinic consultation room",
            "zh": "attentive Chinese physician in clean white coat seated beside desk in bright Beijing hospital consultation room",
            "ru": "calm experienced Russian doctor in clean white coat with stethoscope inside a warm sunlit Moscow medical office",
        },
    ),
    CenaBase(
        numero=21,
        slug_en="auto",
        tipo="category",
        titulo_pt="Categoria: Serviços Automotivos",
        i18n_key="categories.auto",
        subpath_en="servicos-automotivos/automotive-services.jpg",
        subpath_template="servicos-automotivos/automotive-services",
        cena_base_en=(
            "Clean contemporary automotive service center exterior bay at golden daylight, modern "
            "sedan parked safely by diagnostic service entrance"
        ),
        detalhes_culturais={
            "ar": "spotless sunlit modern automotive care bay in Dubai Al Quoz with white modern SUV and clean glass waiting lounge",
            "zh": "clean bright urban automotive service station in Beijing with modern electric sedan parked beside tidy garage bay",
            "ru": "neat contemporary car service center bay in Moscow on clear cool morning with modern sedan pulled into clean entrance",
        },
    ),
    CenaBase(
        numero=22,
        slug_en="auto-fuel",
        tipo="scenario",
        titulo_pt="Abastecer Carro / Posto de Gasolina",
        i18n_key="scenarios.fuel",
        subpath_en="servicos-automotivos/abastecer-carro/refuel_car_in_.jpg",
        subpath_template="servicos-automotivos/abastecer-carro/refuel-car-in-{city}",
        cena_base_en=(
            "Modern sunlit city gas station forecourt, friendly service attendant holding fuel "
            "nozzle near open car fuel cap talking calmly with driver"
        ),
        detalhes_culturais={
            "ar": "clean bright modern fuel station canopy in Dubai on a sunny morning, polite station attendant in crisp uniform assisting driver",
            "zh": "bright modern city refueling station in Beijing with neat fuel island and polite Chinese attendant in work vest",
            "ru": "clean well-lit modern Moscow fuel station forecourt with sleek canopy and attentive station staff helping driver",
        },
    ),
    CenaBase(
        numero=23,
        slug_en="auto-mechanic",
        tipo="scenario",
        titulo_pt="Mecânico / Oficina",
        i18n_key="scenarios.mechanic",
        subpath_en="servicos-automotivos/mecanico/mechanic_workshop_in_newyork.jpg",
        subpath_template="servicos-automotivos/mecanico/mechanic-workshop-in-{city}",
        cena_base_en=(
            "Experienced auto mechanic in clean dark-blue overalls inspecting an open car hood "
            "inside a bright organized diagnostic workshop bay"
        ),
        detalhes_culturais={
            "ar": "clean air-conditioned diagnostic workshop in Dubai, skilled mechanic holding diagnostic tablet beside raised car hood",
            "zh": "tidy bright modern car repair workshop in Beijing, experienced Chinese mechanic explaining engine check near car hood",
            "ru": "organized bright Moscow automotive repair garage bay, capable Russian mechanic inspecting raised car engine cleanly",
        },
    ),
    CenaBase(
        numero=24,
        slug_en="emergency",
        tipo="category",
        titulo_pt="Categoria: Serviços de Emergência",
        i18n_key="categories.emergency",
        subpath_en="servicos-de-emergencia/emergency-services.jpg",
        subpath_template="servicos-de-emergencia/emergency-services",
        cena_base_en=(
            "Calm high-tech municipal 24/7 emergency dispatch command center seen in soft focus, "
            "operators wearing headsets beside glowing wall monitors, reassuring civic professionalism"
        ),
        detalhes_culturais={
            "ar": "sleek modern Dubai emergency operations command room with soft blue accent light and calm uniformed operators with headsets",
            "zh": "organized bright Beijing municipal emergency dispatch center with large clean wall displays in blurred bokeh",
            "ru": "calm modern Moscow emergency response call center with tidy operator desks and reassuring professional atmosphere",
        },
    ),
    CenaBase(
        numero=25,
        slug_en="emergency-fire",
        tipo="scenario",
        titulo_pt="Chamando o Corpo de Bombeiros",
        i18n_key="scenarios.fire",
        subpath_en="servicos-de-emergencia/chamando-o-corpo-de-bombeiros/calling_the_fire_departmen_newyork.jpg",
        subpath_template="servicos-de-emergencia/chamando-o-corpo-de-bombeiros/calling-the-fire-department-{city}",
        cena_base_en=(
            "Clean red emergency fire engine truck parked beside a modern fire station bay in "
            "daylight, confident firefighter in helmet checking gear safely on duty"
        ),
        detalhes_culturais={
            "ar": "modern red-and-silver Dubai civil defense fire truck gleaming in warm sunlight outside a neat contemporary station bay",
            "zh": "clean red urban fire rescue engine parked outside a neat Beijing firehouse while calm firefighter inspects equipment",
            "ru": "distinctive red-and-white Moscow municipal fire truck parked neatly by brick fire station entrance in crisp daylight",
        },
    ),
    CenaBase(
        numero=26,
        slug_en="emergency-police",
        tipo="scenario",
        titulo_pt="Ligando para a Polícia",
        i18n_key="scenarios.police",
        subpath_en="servicos-de-emergencia/ligando-para-a-policia/calling_the_police_newyork.jpg",
        subpath_template="servicos-de-emergencia/ligando-para-a-policia/calling-the-police-{city}",
        cena_base_en=(
            "Calm community police officer in neat uniform standing beside a clean city patrol "
            "car on a sunlit street ready to help a pedestrian with directions or report"
        ),
        detalhes_culturais={
            "ar": "iconic white-and-green Dubai police patrol SUV on clean palm boulevard with friendly uniformed officer assisting politely",
            "zh": "calm Beijing street community police officer in dark navy uniform beside modern patrol vehicle on tidy urban sidewalk",
            "ru": "respectful Moscow municipal police officer in neat uniform standing beside clean patrol car on wide daylight street",
        },
    ),
    CenaBase(
        numero=27,
        slug_en="emergency-medical",
        tipo="scenario",
        titulo_pt="Ligando para Emergência Médica / Ambulância",
        i18n_key="scenarios.medical",
        subpath_en="servicos-de-emergencia/ligando-para-emergencia/calling_medical_emergency_newyork.jpg",
        subpath_template="servicos-de-emergencia/ligando-para-emergencia/calling-medical-emergency-{city}",
        cena_base_en=(
            "Clean modern emergency medical ambulance vehicle ready outside a sunlit hospital "
            "bay with attentive paramedic holding first-aid medical kit bag"
        ),
        detalhes_culturais={
            "ar": "modern white Dubai ambulance parked calmly beside shaded hospital entrance with attentive paramedic in bright uniform",
            "zh": "clean white urban emergency ambulance in Beijing beside hospital driveway with calm medical responder carrying gear",
            "ru": "clean white modern Moscow ambulance parked outside hospital emergency entrance with attentive paramedic holding medical case",
        },
    ),
    CenaBase(
        numero=28,
        slug_en="home",
        tipo="category",
        titulo_pt="Categoria: Serviços Domésticos",
        i18n_key="categories.home",
        subpath_en="servicos-domesticos/household-services.jpg",
        subpath_template="servicos-domesticos/household-services",
        cena_base_en=(
            "Sunlit spotless contemporary apartment living room with indoor plants, neat oak "
            "furniture and large bright balcony windows overlooking peaceful urban neighborhood"
        ),
        detalhes_culturais={
            "ar": "sunlit spacious modern apartment living room in Dubai with travertine floor, light linen sofa and soft desert daylight",
            "zh": "bright warm contemporary Beijing apartment living space with light wood floors, tidy plants and clean afternoon sun",
            "ru": "cozy sunlit modern Moscow apartment living room with warm herringbone wood parquet, neat books and bright window light",
        },
    ),
    CenaBase(
        numero=29,
        slug_en="home-internet",
        tipo="scenario",
        titulo_pt="Instalação de Internet e TV",
        i18n_key="scenarios.internet",
        subpath_en="servicos-domesticos/servicos-de-instalacao-de-internet-e-tv-a-cabo/hiring_internet_services_in_newyork.jpg",
        subpath_template="servicos-domesticos/servicos-de-instalacao-de-internet-e-tv-a-cabo/hiring-internet-services-in-{city}",
        cena_base_en=(
            "Polite broadband technician in clean polo shirt kneeling neatly beside a modern "
            "fiber-optic Wi-Fi router on a living room console table checking signal"
        ),
        detalhes_culturais={
            "ar": "clean bright Dubai apartment interior, friendly telecom technician connecting sleek white fiber-optic Wi-Fi router",
            "zh": "tidy contemporary Beijing apartment room, polite Chinese broadband engineer testing modern dual-band fiber router",
            "ru": "bright neat Moscow apartment living room, attentive Russian internet technician plugging fiber patch cord into router",
        },
    ),
    CenaBase(
        numero=30,
        slug_en="home-gardening",
        tipo="scenario",
        titulo_pt="Serviços de Jardinagem",
        i18n_key="scenarios.gardening",
        subpath_en="servicos-domesticos/servicos-de-jardinagem/scheduling_gardening_services_in_newyork.jpg",
        subpath_template="servicos-domesticos/servicos-de-jardinagem/scheduling-gardening-services-in-{city}",
        cena_base_en=(
            "Smiling residential gardener in sunlit hat and canvas apron trimming lush green "
            "courtyard shrubs carefully with garden shears"
        ),
        detalhes_culturais={
            "ar": "sunny villa courtyard garden in Dubai Arabian Ranches with bougainvillea and palms, attentive gardener tending green hedge",
            "zh": "peaceful landscaped residential courtyard garden in Beijing with bamboo and ornamental bushes, friendly gardener pruning gently",
            "ru": "green summer courtyard garden at a Russian home outside Moscow with birch trees and flowerbeds, cheerful gardener tending roses",
        },
    ),
    CenaBase(
        numero=31,
        slug_en="home-cleaning",
        tipo="scenario",
        titulo_pt="Serviços de Limpeza",
        i18n_key="scenarios.cleaning",
        subpath_en="servicos-domesticos/servicos-de-limpeza/scheduling_cleaning_services_newyork.jpg",
        subpath_template="servicos-domesticos/servicos-de-limpeza/scheduling-cleaning-services-{city}",
        cena_base_en=(
            "Professional smiling home cleaning specialist wearing tidy uniform carrying organized "
            "cleaning caddy inside a sparkling bright modern kitchen"
        ),
        detalhes_culturais={
            "ar": "gleaming modern marble apartment kitchen in Dubai, smiling housekeeping specialist wiping clean stone island counter",
            "zh": "spotless bright contemporary Beijing apartment kitchen, neat housekeeping worker wiping glass dining table cleanly",
            "ru": "tidy bright modern Moscow apartment kitchen, friendly cleaning specialist holding spray bottle and microfiber cloth",
        },
    ),
    CenaBase(
        numero=32,
        slug_en="home-renovation",
        tipo="scenario",
        titulo_pt="Reforma e Construção",
        i18n_key="scenarios.renovation",
        subpath_en="servicos-domesticos/servicos-de-reforma-e-construcao/construction_renovation_service_in_newyork.jpg",
        subpath_template="servicos-domesticos/servicos-de-reforma-e-construcao/construction-renovation-service-in-{city}",
        cena_base_en=(
            "Capable renovation contractor in clean work vest holding rolled architectural floor "
            "plans beside natural wood paint samples inside an apartment being remodeled"
        ),
        detalhes_culturais={
            "ar": "sunlit villa interior remodel in Dubai, smart architect-contractor holding floor blueprint and stone tile sample",
            "zh": "bright apartment interior remodel in Beijing, calm Chinese renovation supervisor measuring bright wall with laser meter",
            "ru": "modern bright Moscow apartment under clean interior renovation, experienced Russian foreman discussing blueprint plans",
        },
    ),
    CenaBase(
        numero=33,
        slug_en="pets",
        tipo="category",
        titulo_pt="Categoria: Serviços para Pets",
        i18n_key="categories.pets",
        subpath_en="servicos-para-pets/pet-services.jpg",
        subpath_template="servicos-para-pets/pet-services",
        cena_base_en=(
            "Heartwarming sunlit portrait of a happy golden dog and fluffy domestic cat relaxing "
            "together beside a park bench and pet carrier outdoors"
        ),
        detalhes_culturais={
            "ar": "bright shaded neighborhood park lawn in Dubai with healthy happy golden dog wearing smart collar on morning walk",
            "zh": "sunny tree-lined pet-friendly park pathway in Beijing with cheerful corgi dog and sleek tabby cat resting calmly",
            "ru": "leafy Moscow boulevard park bench in soft afternoon sunlight with happy friendly retriever dog looking attentively",
        },
    ),
    CenaBase(
        numero=34,
        slug_en="pets-shop",
        tipo="scenario",
        titulo_pt="Pet Shop",
        i18n_key="scenarios.shop",
        subpath_en="servicos-para-pets/pet-shop/pet_shop_in_newyork.jpg",
        subpath_template="servicos-para-pets/pet-shop/pet-shop-in-{city}",
        cena_base_en=(
            "Warm cheerful neighborhood pet shop interior, smiling store clerk behind counter "
            "near colorful pet toys and tidy shelves of treats greeting an owner holding a small dog"
        ),
        detalhes_culturais={
            "ar": "bright modern boutique pet shop in Dubai JLT with friendly clerk handing natural dog treats beside neatly stocked shelves",
            "zh": "cute bright modern pet boutique in Beijing with tidy wooden shelves, toys, and friendly clerk smiling beside cat carrier",
            "ru": "warm cozy urban pet store in Moscow with friendly clerk showing pet accessories while playful dog waits calmly",
        },
    ),
    CenaBase(
        numero=35,
        slug_en="pets-vet",
        tipo="scenario",
        titulo_pt="Clínica Veterinária",
        i18n_key="scenarios.vet",
        subpath_en="servicos-para-pets/veterinario/veterinary_clinic_in_newyork.jpg",
        subpath_template="servicos-para-pets/veterinario/veterinary-clinic-in-{city}",
        cena_base_en=(
            "Gentle veterinarian in clean light-blue scrubs with stethoscope softly examining a "
            "calm healthy cat on a clean stainless exam table in a bright vet clinic"
        ),
        detalhes_culturais={
            "ar": "modern bright veterinary clinic in Dubai, caring vet in teal scrubs gently checking a calm house cat on clean exam table",
            "zh": "clean sunlit pet hospital examination room in Beijing, kind Chinese veterinarian smiling gently while examining happy puppy",
            "ru": "bright calm Moscow veterinary clinic examination room, gentle Russian vet in medical scrubs comforting a tabby cat",
        },
    ),
    CenaBase(
        numero=36,
        slug_en="professional",
        tipo="category",
        titulo_pt="Categoria: Serviços Profissionais",
        i18n_key="categories.professional",
        subpath_en="servicos-profissionais/professional-services.jpg",
        subpath_template="servicos-profissionais/professional-services",
        cena_base_en=(
            "Sleek contemporary glass business district skyline street view at clear morning "
            "sunlight, professionals walking briskly in tailored coats and blazers"
        ),
        detalhes_culturais={
            "ar": "modern sunlit pedestrian plaza among glass financial towers in DIFC Dubai with professionals walking calmly in tailored attire",
            "zh": "modern sunlit Beijing CBD skyscraper avenue near Guomao with clean glass towers and professionals carrying briefcases",
            "ru": "modern glass skyscraper plaza at Moscow International Business Center in crisp daylight with brisk businesspeople",
        },
    ),
    CenaBase(
        numero=37,
        slug_en="professional-lawyer",
        tipo="scenario",
        titulo_pt="Advogado / Consultoria Jurídica",
        i18n_key="scenarios.lawyer",
        subpath_en="servicos-profissionais/advogados-e-escritorios-de-advocacia/legal_services_in_newyork.jpg",
        subpath_template="servicos-profissionais/advogados-e-escritorios-de-advocacia/legal-services-in-{city}",
        cena_base_en=(
            "Distinguished attorney in tailored suit sitting in a refined law office with neat "
            "hardcover legal books blurred behind, attentively reading a contract with a client"
        ),
        detalhes_culturais={
            "ar": "refined wood-and-glass law office in Dubai DIFC, sharp confident legal counsel reviewing contract calmly with client",
            "zh": "dignified bright law firm office in Beijing Chaoyang with bookshelves, attentive Chinese attorney discussing folder",
            "ru": "classic modern Moscow legal office with neat bookshelves and warm desk lamp, composed Russian lawyer advising client",
        },
    ),
    CenaBase(
        numero=38,
        slug_en="professional-registry",
        tipo="scenario",
        titulo_pt="Cartório / Registro de Documentos",
        i18n_key="scenarios.registry",
        subpath_en="servicos-profissionais/cartorio/registry_office_in_newyork.jpg",
        subpath_template="servicos-profissionais/cartorio/registry-office-in-{city}",
        cena_base_en=(
            "Clean well-organized civic registry service counter, polite clerk inspecting "
            "stamped official folder and passport documents for a citizen"
        ),
        detalhes_culturais={
            "ar": "ultra-modern bright government service center in Dubai, neat clerk behind clean glass counter reviewing certificate folder",
            "zh": "bright organized civil registry service hall in Beijing, polite Chinese clerk checking notarized document folder cleanly",
            "ru": "neat bright modern Moscow civil registry / notary service desk, composed clerk reviewing official folder carefully",
        },
    ),
    CenaBase(
        numero=39,
        slug_en="professional-accounting",
        tipo="scenario",
        titulo_pt="Contador / Finanças Empresariais",
        i18n_key="scenarios.accounting",
        subpath_en="servicos-profissionais/contadores/accounting_services_in_newyork.jpg",
        subpath_template="servicos-profissionais/contadores/accounting-services-in-{city}",
        cena_base_en=(
            "Friendly certified accountant sitting across clean oak desk pointing politely to "
            "printed financial charts and open laptop in sunny consulting office"
        ),
        detalhes_culturais={
            "ar": "bright modern accounting consultancy room in Dubai Business Bay, smiling financial advisor discussing tax summary",
            "zh": "clean sunlit accounting advisory desk in Beijing, focused Chinese CPA consultant reviewing printed financial ledger",
            "ru": "warm well-lit Moscow accounting office with calculator and neat folders, friendly Russian accountant explaining report",
        },
    ),
    CenaBase(
        numero=40,
        slug_en="professional-realty",
        tipo="scenario",
        titulo_pt="Corretor de Imóveis / Real Estate",
        i18n_key="scenarios.realty",
        subpath_en="servicos-profissionais/corretores-de-imoveis/real_estate_agents_in_newyork.jpg",
        subpath_template="servicos-profissionais/corretores-de-imoveis/real-estate-agents-in-{city}",
        cena_base_en=(
            "Enthusiastic real estate agent in smart blazer holding apartment keys standing in a "
            "bright empty luxury apartment living room with panoramic city window"
        ),
        detalhes_culturais={
            "ar": "sunlit high-floor luxury apartment in Dubai Marina, confident real estate agent gesturing warmly toward sea-and-skyline balcony",
            "zh": "bright sunny modern apartment model room in Beijing, smart Chinese real estate broker holding house key smiling",
            "ru": "spacious sunny Moscow high-rise apartment living room, polite Russian realtor in tailored coat welcoming client with keys",
        },
    ),
    CenaBase(
        numero=41,
        slug_en="professional-postal",
        tipo="scenario",
        titulo_pt="Correios / Serviços Postais",
        i18n_key="scenarios.postal",
        subpath_en="servicos-profissionais/servicos-postais/postal_service_newyork.jpg",
        subpath_template="servicos-profissionais/servicos-postais/postal-service-{city}",
        cena_base_en=(
            "Friendly post office counter clerk weighing a neatly taped brown cardboard parcel "
            "box on a digital scale inside a clean bright postal branch"
        ),
        detalhes_culturais={
            "ar": "modern bright express postal parcel counter in Dubai, neat clerk smiling while weighing sealed cardboard shipment box",
            "zh": "tidy bright modern courier and postal branch counter in Beijing, polite clerk scanning brown shipping parcel",
            "ru": "clean light-filled modern Moscow post office counter, friendly clerk helping customer weigh a neat shipping parcel",
        },
    ),
    CenaBase(
        numero=42,
        slug_en="travel-main",
        tipo="category",
        titulo_pt="Categoria: Viagens e Turismo",
        i18n_key="categories.travel-main",
        subpath_en="viajens-e-turismo/viajens-e-turismo.jpg",
        subpath_template="viajens-e-turismo/viajens-e-turismo",
        cena_base_en=(
            "Inspiring sunlit iconic landmark skyline view framed cleanly with palm trees or "
            "scenic riverside boulevard, golden travel photography mood"
        ),
        detalhes_culturais={
            "ar": "sweeping golden hour architectural view of Dubai creek promenade with iconic futuristic skyline and calm water",
            "zh": "panoramic clear daylight view overlooking historic red palace pavilions and autumn trees of Beijing beside tranquil moat",
            "ru": "classic golden morning skyline view across the Moskva river toward sunlit historic domes and clean embankment promenade",
        },
    ),
    CenaBase(
        numero=43,
        slug_en="travel-checkin",
        tipo="scenario",
        titulo_pt="Check-in e Embarque no Aeroporto",
        i18n_key="scenarios.checkin",
        subpath_en="viajens-e-turismo/check-in-e-embarque/check-in_and_boarding_for_newyork.jpg",
        subpath_template="viajens-e-turismo/check-in-e-embarque/check-in-and-boarding-for-{city}",
        cena_base_en=(
            "Spacious airy international airport departure terminal, smiling airline check-in "
            "agent behind desk politely accepting a passport with suitcases beside counter"
        ),
        detalhes_culturais={
            "ar": "grand sunlit international airport terminal in Dubai with iconic soaring palms and polite smiling check-in agent",
            "zh": "huge sunlit modern Beijing international airport hall with soaring curved ceiling and helpful airline desk agent",
            "ru": "sleek bright Moscow international airport check-in hall, friendly airline clerk handing boarding pass politely",
        },
    ),
    CenaBase(
        numero=44,
        slug_en="travel-directions",
        tipo="scenario",
        titulo_pt="Pedindo Direções na Cidade",
        i18n_key="scenarios.directions",
        subpath_en="viajens-e-turismo/direcao-em-new-york/directions_newyork.jpg",
        subpath_template="viajens-e-turismo/direcao-em-{city}/directions-{city}",
        cena_base_en=(
            "Friendly local pedestrian in casual city clothes gesturing helpfully down a sunny "
            "tree-lined sidewalk while talking to a traveler with a small daypack"
        ),
        detalhes_culturais={
            "ar": "friendly Dubai local pedestrian gesturing down a sunny shaded palm boulevard near modern tram stop in soft focus",
            "zh": "helpful Beijing local smiling on a clean wide sidewalk lined with ginkgo trees pointing the way gently to a visitor",
            "ru": "kind Moscow pedestrian in smart trench coat pointing cheerfully down a historic cobblestone avenue near metro entrance bokeh",
        },
    ),
    CenaBase(
        numero=45,
        slug_en="travel-hotel",
        tipo="scenario",
        titulo_pt="Reserva em Hotel / Recepção",
        i18n_key="scenarios.hotel",
        subpath_en="viajens-e-turismo/reserva-em-hotel-em-new-york/reservein_hotel_newyork.jpg",
        subpath_template="viajens-e-turismo/reserva-em-hotel-em-{city}/reservein-hotel-{city}",
        cena_base_en=(
            "Warm luxury boutique hotel reception desk, welcoming receptionist in tailored suit "
            "handing over keycard folder to arriving guest with rolling suitcase"
        ),
        detalhes_culturais={
            "ar": "serene five-star Dubai hotel lobby with warm travertine marble and soft golden arch lighting, smiling concierge welcoming guest",
            "zh": "elegant contemporary Beijing hotel reception desk with warm stone wall and tranquil floral arrangement, smiling clerk assisting guest",
            "ru": "refined classic Moscow boutique hotel lobby with warm brass lighting and polite suited receptionist handing room keycard",
        },
    ),
)


def ler_chave_env(nome_var: str, env_path: Path = ENV_PATH) -> str:
    """Lê uma chave do ambiente atual ou do arquivo `.env` local (ignorando linhas comentadas)."""
    direta = os.environ.get(nome_var, "").strip()
    if direta:
        return direta
    if not env_path.exists():
        return ""
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        linha = raw.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        k, v = linha.split("=", 1)
        if k.strip() == nome_var:
            return v.strip().strip('"').strip("'")
    return ""


def montar_caminho_relativo(cena: CenaBase, idioma: IdiomaAlvo, formato: str = "jpg") -> Path:
    """Monta o caminho relativo esperado sob `assets/icons/{pasta_icons}/`."""
    ext = formato.lower().lstrip(".")
    rel_sem_ext = cena.subpath_template.format(city=idioma.cidade_slug)
    return Path(idioma.pasta_icons) / f"{rel_sem_ext}.{ext}"


def montar_prompt_realista(cena: CenaBase, idioma: IdiomaAlvo) -> str:
    """Constrói o prompt culturalmente adaptado com guardrails contra distorções de IA."""
    detalhe_local = cena.detalhes_culturais[idioma.codigo]
    return (
        f"{cena.cena_base_en}. Localized in {idioma.cidade_en}: {detalhe_local}, "
        f"{idioma.ambiente_en}. {ANTI_DISTORTION_SUFFIX}"
    )


def construir_catalogo_completo(
    idiomas: Optional[Iterable[str]] = None,
    formato: str = "jpg",
) -> List[Dict[str, Any]]:
    """Retorna a lista ordenada dos itens (45 por idioma, total 135 para ar/zh/ru)."""
    codigos = list(idiomas) if idiomas is not None else ["ar", "zh", "ru"]
    itens: List[Dict[str, Any]] = []
    indice_global = 0
    for codigo in codigos:
        if codigo not in IDIOMAS_ALVO:
            raise ValueError(f"Idioma não suportado: {codigo!r}. Use ar, zh ou ru.")
        alvo = IDIOMAS_ALVO[codigo]
        for cena in CENAS_BASE:
            indice_global += 1
            rel_path = montar_caminho_relativo(cena, alvo, formato=formato)
            itens.append(
                {
                    "ordem_global": indice_global,
                    "numero_cena": cena.numero,
                    "idioma": codigo,
                    "nome_idioma": alvo.nome_pt,
                    "slug_en": cena.slug_en,
                    "tipo": cena.tipo,
                    "shared_note": cena.shared_note,
                    "titulo_pt": cena.titulo_pt,
                    "i18n_key": cena.i18n_key,
                    "subpath_en": cena.subpath_en,
                    "caminho_relativo": rel_path.as_posix(),
                    "caminho_absoluto": str(ICONS_DIR / rel_path),
                    "prompt": montar_prompt_realista(cena, alvo),
                }
            )
    return itens


def validar_catalogo_completo() -> Dict[str, Any]:
    """Valida unicidade, cobertura exata das 45 cenas × 3 idiomas (= 135) e ausência de vazios."""
    itens = construir_catalogo_completo()
    caminhos = [item["caminho_relativo"] for item in itens]
    caminhos_en = [cena.subpath_en for cena in CENAS_BASE]
    prompts = [item["prompt"] for item in itens]

    duplicados = [p for p in set(caminhos) if caminhos.count(p) > 1]
    duplicados_en = [p for p in set(caminhos_en) if caminhos_en.count(p) > 1]
    vazios = [item["ordem_global"] for item in itens if not item["prompt"].strip()]

    return {
        "total_cenas_base": len(CENAS_BASE),
        "total_idiomas": len(IDIOMAS_ALVO),
        "total_imagens": len(itens),
        "caminhos_unicos": len(set(caminhos)),
        "duplicados": duplicados,
        "duplicados_en": duplicados_en,
        "prompts_vazios": vazios,
        "valido": (
            len(CENAS_BASE) == 45
            and len(itens) == 135
            and len(set(caminhos)) == 135
            and not duplicados
            and not duplicados_en
            and not vazios
        ),
    }


def otimizar_e_salvar_imagem(
    imagem_bytes: bytes,
    destino: Path,
    formato: str = "jpg",
    max_lado: int = MAX_IMAGE_SIDE_PX,
    alvo_max_bytes: int = TARGET_MAX_BYTES,
) -> Tuple[int, bool]:
    """
    Salva a imagem em `destino`, reduzindo resolução (`<= 1080px`) e ajustando qualidade
    para ficar idealmente abaixo de `150 KB` quando `Pillow` estiver disponível.

    Retorna `(tamanho_final_bytes, foi_otimizada_com_pillow)`.
    """
    destino.parent.mkdir(parents=True, exist_ok=True)
    fmt = formato.lower().lstrip(".")
    if Image is None:
        destino.write_bytes(imagem_bytes)
        return len(imagem_bytes), False

    with Image.open(io.BytesIO(imagem_bytes)) as img_raw:
        img = img_raw.convert("RGB")
        largura, altura = img.size
        maior = max(largura, altura)
        if maior > max_lado:
            escala = max_lado / float(maior)
            novo_tamanho = (max(1, int(largura * escala)), max(1, int(altura * escala)))
            resampler = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
            img = img.resize(novo_tamanho, resampler)

        pil_fmt = "WEBP" if fmt == "webp" else "JPEG"
        melhor_buffer: Optional[bytes] = None
        for qualidade in (84, 78, 72, 65, 58):
            buf = io.BytesIO()
            save_kwargs: Dict[str, Any] = {"format": pil_fmt, "quality": qualidade}
            if pil_fmt == "JPEG":
                save_kwargs.update({"optimize": True, "progressive": True})
            else:
                save_kwargs.update({"method": 6})
            img.save(buf, **save_kwargs)
            dados = buf.getvalue()
            melhor_buffer = dados
            if len(dados) <= alvo_max_bytes:
                break

        final_bytes = melhor_buffer if melhor_buffer is not None else imagem_bytes
        destino.write_bytes(final_bytes)
        return len(final_bytes), True


def gerar_imagem_via_nanogpt(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_NANOGPT_MODEL,
    resolution: str = "1k",
    session: Optional[Any] = None,
    timeout: float = 120.0,
) -> bytes:
    """Chama `POST https://nano-gpt.com/api/v1/images` e retorna os bytes decodificados da imagem."""
    http = session or requests
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "prompt": prompt,
        "resolution": resolution,
        "response_format": "b64_json",
        "n": 1,
    }
    resp = http.post(NANOGPT_IMAGE_ENDPOINT, headers=headers, json=payload, timeout=timeout)
    if resp.status_code == 402:
        raise RuntimeError("HTTP 402: Saldo insuficiente na conta NanoGPT.")
    if resp.status_code >= 400:
        raise RuntimeError(f"Erro HTTP {resp.status_code} na NanoGPT Image API: {resp.text[:300]}")

    body = resp.json()
    data = body.get("data") or []
    if not data:
        raise RuntimeError(f"Resposta inesperada sem campo 'data': {str(body)[:250]}")

    item = data[0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    if item.get("url"):
        img_resp = http.get(item["url"], timeout=timeout)
        if img_resp.status_code >= 400:
            raise RuntimeError(f"Falha ao baixar URL assinada ({img_resp.status_code}).")
        return img_resp.content
    raise RuntimeError("Item retornado pela API não contém 'b64_json' nem 'url'.")


def gerar_imagem_via_google_imagen(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_GOOGLE_MODEL,
    aspect_ratio: str = "16:9",
    session: Optional[Any] = None,
    timeout: float = 120.0,
) -> bytes:
    """Chama endpoint oficial `predict` do Imagen no Google AI Studio e retorna os bytes."""
    http = session or requests
    url = f"{GOOGLE_IMAGEN_ENDPOINT_TEMPLATE.format(model=model)}?key={api_key}"
    payload = {
        "instances": [{"prompt": prompt}],
        "parameters": {
            "sampleCount": 1,
            "aspectRatio": aspect_ratio,
        },
    }
    resp = http.post(url, json=payload, timeout=timeout)
    if resp.status_code >= 400:
        raise RuntimeError(
            f"Erro HTTP {resp.status_code} na Google AI Studio Imagen API: {resp.text[:300]}"
        )
    preds = resp.json().get("predictions") or []
    if not preds or not preds[0].get("bytesBase64Encoded"):
        raise RuntimeError(f"Resposta inesperada do Imagen: {str(resp.text)[:250]}")
    return base64.b64decode(preds[0]["bytesBase64Encoded"])


def listar_modelos_nanogpt(api_key: str, session: Optional[Any] = None) -> List[Dict[str, Any]]:
    """Consulta modelos de imagem disponíveis e preços em `GET /api/v1/image-models?detailed=true`."""
    http = session or requests
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    resp = http.get(NANOGPT_MODELS_ENDPOINT, headers=headers, timeout=30.0)
    resp.raise_for_status()
    payload = resp.json()
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        return payload.get("data") or payload.get("models") or []
    return []


def gerar_documento_catalogo(
    output_path: Path = DEFAULT_DOC_PATH,
    formato: str = "jpg",
) -> Path:
    """Escreve o plano completo + todos os 135 prompts organizados em Markdown."""
    catalogo = construir_catalogo_completo(formato=formato)
    por_idioma: Dict[str, List[Dict[str, Any]]] = {"ar": [], "zh": [], "ru": []}
    for item in catalogo:
        por_idioma[item["idioma"]].append(item)

    linhas: List[str] = [
        "# MÉDIO PRAZO — Plano Completo das 135 Imagens Realistas & Expansão do `constants/content.ts` (`ar`, `zh`, `ru`)",
        "",
        "> **Regra de ouro antes de rodar qualquer geração paga:** conclua primeiro as traduções **`2066..6080`** na NanoGPT (preservando os ~`US$ 3,02` atuais para texto). Só depois execute este catálogo de imagens!",
        "",
        "> **Objetivo de qualidade:** **`135` fotografias realistas inéditas** (**`45` cenários únicos × `3` idiomas: Árabe/Dubai, Chinês/Pequim e Russo/Moscou**), adaptadas à cultura cotidiana de cada país, **sem distorções de mãos/rostos ou textos ilegíveis**, otimizadas idealmente para **`< 150 KB`** (`<= 1080px`).",
        "",
        "---",
        "",
        "## 1. Google Labs Flow Dá Para Automatizar? (Resposta Técnica Transparente)",
        "",
        "- **Não oficialmente:** o **Google Labs Flow** (`labs.google/fx` / `flow.google`) é uma interface web para usuários finais movida a créditos mensais de consumidor (no seu print: **`562 créditos PRO`** restantes até `12 de jan., 11:56`), **sem API REST pública oficial** para scripts em lote.",
        "- **Por que NÃO usar robôs/scrapers no Flow:** tentar automatizar cliques/cookies do Flow com Puppeteer/Playwright viola os Termos de Serviço da plataforma, quebra facilmente quando o layout web muda e coloca sua conta Google PRO em risco de suspensão.",
        "- **Os dois caminhos seguros para gerar as 135 imagens:**",
        "  1. **Caminho A — Custo `$0,00` extra (Manual organizado no Google Flow PRO / ImageFX):** use os **135 prompts exatos** listados nas Seções 4, 5 e 6 abaixo (um idioma por vez — ex.: 15 a 45 imagens por sessão) no próprio Flow PRO sem pagar nada a mais, baixando direto para os caminhos listados.",
        "  2. **Caminho B — 100% Automático via Script Oficial ([`Fluentli_Automacao/gerar_imagens_content.py`](../../../Fluentli_Automacao/gerar_imagens_content.py)):** quando terminar as traduções `2066..6080`, rode com `--executar` usando a **API oficial da NanoGPT (`POST https://nano-gpt.com/api/v1/images`)** com modelos fotorrealistas econômicos (`seedream-v4`, `imagen-3-fast`, `flux-pro`) ou a **API oficial de desenvolvedor do Google AI Studio (`Imagen`)**.",
        "",
        "| Estratégia | Custo para `135` Imagens | Automático via Terminal? | Risco de Bloqueio / Distorção | Recomendação |",
        "| :--- | :---: | :---: | :---: | :--- |",
        "| **Google Flow PRO (Manual)** | **`$0,00` extra** *(usa créditos Flow PRO)* | Não *(copiar e colar por lote)* | Zero bloqueio · Qualidade Imagen excelente | Bom se sobrar créditos Flow após vídeos Cinema |",
        "| **NanoGPT API (`Seedream` / `Imagen Fast`)** | **~`$2,43 – $2,70` USD** | **Sim (`--executar`)** | Zero bloqueio · Otimização automática `<150KB` | **Melhor custo-benefício automático pós-tradução** |",
        "| **NanoGPT API (`Flux Pro` / `Nano Banana`)** | **~`$4,05 – $5,94` USD** | **Sim (`--executar`)** | Qualidade premium · Custo intermediário | Opcional se houver saldo folgado |",
        "| **DALL-E 3 (OpenAI)** | `$5,40 – $10,80` USD | Sim | Mais caro + pele com aspecto plástico/CGI | **Evitar** neste lote |",
        "",
        "---",
        "",
        "## 2. Como Evitamos Imagens Distorcidas e Letras Borradas",
        "",
        "Todos os 135 prompts deste plano aplicam 4 travas automáticas no `gerar_imagens_content.py`:",
        "1. **Estética fotográfica real (`35mm DSLR, 50mm f/2.8`):** evita visual 3D plástico ou pintura digital.",
        "2. **Geometria natural e anatomia de mãos:** posicionamento relaxado/segurando objetos simples sem pedidos complexos de múltiplos dedos.",
        "3. **Blindagem contra placas com alfabeto árabe/chinês/cirílico inventado:** fundo com `shallow depth of field` (*bokeh*) mantendo fachadas e letreiros desfocados naturalmente — assim a IA nunca gera caracteres árabes, hanzi ou cirílicos deformados.",
        "4. **Compressão mobile (`<= 1080px`, alvo `< 150 KB`):** evita inflar o instalador `.aab` / `.ipa` como os antigos arquivos de 19–29 MB em `assets/images` apontados no [`QA_Report.md`](../../06_qualidade_e_relatorios/QA_Report.md).",
        "",
        "---",
        "",
        "## 3. Comandos Prontos do Script (Rodar Só Após Concluir `2066..6080`)",
        "",
        "```powershell",
        "# 1. Simulação 100% grátis (custo $0,00) conferindo os 135 destinos em assets/icons:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --dry-run",
        "",
        "# 2. Consultar modelos de imagem e preços atualizados na NanoGPT:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --listar-modelos",
        "",
        "# 3. Piloto real de 3 imagens (1 de Dubai, 1 de Pequim, 1 de Moscou) após terminar traduções:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --executar --limite 1 --idioma ar",
        "",
        "# 4. Lote completo de 1 idioma (45 imagens) ou todos (135 imagens), pulando arquivos já existentes:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --executar --idioma ar --modelo seedream-v4",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --executar --formato webp --modelo seedream-v4",
        "```",
        "",
        "> **Passo seguinte depois das 135 imagens geradas:** criar os blocos `'ar'`, `'zh'` e `'ru'` dentro de `SCENARIO_DATA` em [`constants/content.ts`](../../../constants/content.ts) (e chaves em `locales/`) ligando cada `require('../assets/icons/...')` exatamente aos caminhos abaixo.",
        "",
        "---",
        "",
    ]

    secoes = [
        ("ar", "## 4. Catálogo — Árabe (`ar`) · Dubai, Emirados Árabes (`assets/icons/arabe-dubai/`) — 45 Imagens"),
        ("zh", "## 5. Catálogo — Chinês (`zh`) · Pequim, China (`assets/icons/chines-pequim/`) — 45 Imagens"),
        ("ru", "## 6. Catálogo — Russo (`ru`) · Moscou, Rússia (`assets/icons/russia-moskva/`) — 45 Imagens"),
    ]

    for codigo, cabecalho in secoes:
        linhas.append(cabecalho)
        linhas.append("")
        linhas.append(
            "*(Nota de espelhamento: as entradas `#1`, `#6`, `#7` e `#17` atendem tanto a Categoria quanto o Cenário único, replicando exatamente a proporção 49 entradas / 45 arquivos do `'en'`.)*"
        )
        linhas.append("")
        for item in por_idioma[codigo]:
            nota = f" *({item['shared_note']})*" if item["shared_note"] else ""
            linhas.append(
                f"### `{item['numero_cena']:02d}/45` · {item['titulo_pt']} (`{item['i18n_key']}`){nota}"
            )
            linhas.append(f"- **Salvar em:** `assets/icons/{item['caminho_relativo']}` *(espelho EN: `{item['subpath_en']}`)*")
            linhas.append(f"- **Prompt:** `{item['prompt']}`")
            linhas.append("")
        linhas.append("---")
        linhas.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(linhas), encoding="utf-8")
    return output_path


def executar_lote(
    itens: List[Dict[str, Any]],
    executar: bool,
    provedor: str,
    modelo: str,
    api_key: str,
    formato: str,
    limite: Optional[int],
    inicio: int,
    atraso: float,
    sobrescrever: bool,
    gerador_fn: Optional[Callable[[str], bytes]] = None,
) -> Dict[str, Any]:
    """Executa simulação (`dry-run`) ou geração real via API oficial com retomada idempotente."""
    selecionados = [it for it in itens if it["numero_cena"] >= inicio]
    if limite is not None:
        selecionados = selecionados[: max(0, limite)]

    geradas = 0
    puladas = 0
    simuladas = 0
    otimizadas_pil = 0
    bytes_totais = 0

    for idx, item in enumerate(selecionados, start=1):
        destino = Path(item["caminho_absoluto"])
        if destino.exists() and not sobrescrever:
            puladas += 1
            print(f"[PULADO] {item['ordem_global']:03d} -> {item['caminho_relativo']} (já existe)")
            continue

        if not executar:
            simuladas += 1
            print(
                f"[DRY-RUN {item['idioma']} #{item['numero_cena']:02d}] "
                f"destino=assets/icons/{item['caminho_relativo']} | prompt={item['prompt'][:95]}..."
            )
            continue

        if gerador_fn is not None:
            raw_bytes = gerador_fn(item["prompt"])
        elif provedor == "nanogpt":
            raw_bytes = gerar_imagem_via_nanogpt(item["prompt"], api_key=api_key, model=modelo)
        elif provedor == "google":
            raw_bytes = gerar_imagem_via_google_imagen(item["prompt"], api_key=api_key, model=modelo)
        else:
            raise ValueError(f"Provedor inválido: {provedor!r}")

        tamanho, usou_pil = otimizar_e_salvar_imagem(raw_bytes, destino, formato=formato)
        geradas += 1
        bytes_totais += tamanho
        if usou_pil:
            otimizadas_pil += 1
        print(
            f"[OK {idx}/{len(selecionados)}] {item['caminho_relativo']} "
            f"({tamanho / 1024:.1f} KB, pil={usou_pil})"
        )
        if atraso > 0 and idx < len(selecionados):
            time.sleep(atraso)

    return {
        "selecionados": len(selecionados),
        "simuladas": simuladas,
        "geradas": geradas,
        "puladas": puladas,
        "otimizadas_pil": otimizadas_pil,
        "bytes_totais": bytes_totais,
        "pil_disponivel": Image is not None,
    }


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gerador e exportador dos 135 prompts realistas de Card 1 (ar, zh, ru)."
    )
    parser.add_argument(
        "--idioma",
        choices=["todos", "ar", "zh", "ru"],
        default="todos",
        help="Filtrar por idioma específico ou processar os 3 novos idiomas (padrão: todos).",
    )
    parser.add_argument(
        "--formato",
        choices=["jpg", "webp"],
        default="jpg",
        help="Extensão final dos assets (padrão: jpg para espelhar assets/icons; ou webp).",
    )
    parser.add_argument(
        "--provedor",
        choices=["nanogpt", "google"],
        default="nanogpt",
        help="API oficial usada quando --executar estiver ativo (padrão: nanogpt).",
    )
    parser.add_argument(
        "--modelo",
        default="",
        help="Slug do modelo de imagem (ex.: seedream-v4, flux-1.1-pro, imagen-3.0-generate-002).",
    )
    parser.add_argument("--inicio", type=int, default=1, help="Número inicial da cena (1..45).")
    parser.add_argument("--limite", type=int, default=None, help="Limite máximo de imagens neste lote.")
    parser.add_argument("--atraso", type=float, default=1.0, help="Pausa em segundos entre chamadas.")
    parser.add_argument("--sobrescrever", action="store_true", help="Regerar mesmo se arquivo existir.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Modo explícito de simulação sem gasto (padrão caso --executar não seja passado).",
    )
    parser.add_argument(
        "--executar",
        action="store_true",
        help="ATENÇÃO: ativa chamadas reais pagas à API escolhida.",
    )
    parser.add_argument(
        "--export-prompts",
        action="store_true",
        help="Regera o arquivo Markdown com todos os 135 prompts prontos.",
    )
    parser.add_argument(
        "--saida-doc",
        default=str(DEFAULT_DOC_PATH),
        help="Caminho do Markdown ao usar --export-prompts.",
    )
    parser.add_argument(
        "--listar-modelos",
        action="store_true",
        help="Lista modelos de imagem disponíveis na NanoGPT via GET /api/v1/image-models.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    validacao = validar_catalogo_completo()
    if not validacao["valido"]:
        raise RuntimeError(f"Catálogo inválido: {validacao}")

    if args.export_prompts:
        out = gerar_documento_catalogo(Path(args.saida_doc), formato=args.formato)
        print(f"CATALOGO_EXPORTADO: {out} ({validacao['total_imagens']} prompts)")
        return 0

    if args.listar_modelos:
        key = ler_chave_env("NANOGPT_API_KEY")
        modelos = listar_modelos_nanogpt(key)
        print(json.dumps(modelos[:25], ensure_ascii=False, indent=2))
        return 0

    idiomas_filtro = ["ar", "zh", "ru"] if args.idioma == "todos" else [args.idioma]
    itens = construir_catalogo_completo(idiomas=idiomas_filtro, formato=args.formato)

    api_key = ""
    modelo = args.modelo or (
        DEFAULT_NANOGPT_MODEL if args.provedor == "nanogpt" else DEFAULT_GOOGLE_MODEL
    )
    if args.executar:
        env_var = "NANOGPT_API_KEY" if args.provedor == "nanogpt" else "GEMINI_API_KEY"
        api_key = ler_chave_env(env_var)
        if not api_key:
            raise RuntimeError(
                f"Chave {env_var} não encontrada/ativa para executar o provedor {args.provedor}."
            )

    resumo = executar_lote(
        itens=itens,
        executar=bool(args.executar),
        provedor=args.provedor,
        modelo=modelo,
        api_key=api_key,
        formato=args.formato,
        limite=args.limite,
        inicio=args.inicio,
        atraso=args.atraso,
        sobrescrever=args.sobrescrever,
    )
    print(f"RESUMO_LOTE: {json.dumps(resumo, ensure_ascii=False)}")
    if Image is None:
        print(
            "AVISO: Pillow (PIL) não instalado nesta .venv. Para comprimir automaticamente "
            "para <150 KB / <=1080px ao rodar --executar, instale Pillow na .venv."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
