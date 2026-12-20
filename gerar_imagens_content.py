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

GEMINI_GENERATE_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
REPLICATE_MODEL_ENDPOINT_TEMPLATE = (
    "https://api.replicate.com/v1/models/{model}/predictions"
)
CLOUDFLARE_AI_ENDPOINT_TEMPLATE = (
    "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
)

DEFAULT_CLOUDFLARE_MODEL = "@cf/leonardo/phoenix-1.0"
DEFAULT_CLOUDFLARE_STEPS = 25
DEFAULT_CLOUDFLARE_WIDTH = 768
DEFAULT_CLOUDFLARE_HEIGHT = 1024
DEFAULT_NEGATIVE_PROMPT = (
    "posing for camera, staring directly at camera, static stiff portrait, empty deserted street, "
    "text, letters, words, signs, billboards, banners, license plate text, watermarks, logos, "
    "extra limbs, extra arms, extra fingers, deformed hands, distorted face, mutated anatomy, "
    "double heads, floating objects, 3D CGI render, plastic skin, cartoon, illustration, blur"
)
DEFAULT_NANOGPT_MODEL = "seedream-v4"
DEFAULT_GOOGLE_MODEL = "imagen-3.0-generate-002"
# Nano Banana = modelo de imagem do Gemini (API oficial generateContent do Google AI Studio).
DEFAULT_NANOBANANA_MODEL = "gemini-2.5-flash-image"
DEFAULT_REPLICATE_MODEL = "black-forest-labs/flux-schnell"
MAX_IMAGE_SIDE_PX = 1080
TARGET_MAX_BYTES = 150 * 1024

ANTI_DISTORTION_SUFFIX = (
    "3:4 vertical portrait card framing (slightly wider sides to capture surrounding street life and architecture), "
    "environmental wide-angle 35mm DSLR candid documentary photojournalism, f/2.8, "
    "pure unposed live action captured mid-motion, nobody posing or looking at the camera, "
    "lively bustling public atmosphere full of natural local movement, realistic natural daylight and skin textures, "
    "natural hand anatomy, authentic local landmarks clearly recognizable in soft background bokeh, "
    "strictly NO signs, NO billboards, NO readable text, NO lettering, NO watermarks, no gibberish text, "
    "photorealistic editorial photography, no 3D CGI plastic look, no warped geometry, no extra limbs or distorted faces."
)


class ErroLimiteCotaDiaria(RuntimeError):
    """Sinaliza limite diário ou rate-limit (HTTP 429) para pausa segura preservando progresso."""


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
            "Inside a bright contemporary 2026 men's barbershop with classic leather barber chairs, "
            "warm illuminated mirrors and neat grooming counter, one friendly local barber standing beside a classic chair "
            "in a relaxed welcoming natural pose (arms resting naturally, no complex hand-tool interaction) with smiling clients seated in soft background"
        ),
        detalhes_culturais={
            "ar": "upscale bright contemporary men's grooming barbershop in Dubai Marina UAE with warm stone and glass windows, welcoming Arab barber in crisp black apron smiling calmly beside a classic leather chair with other seated clients in background bokeh",
            "zh": "clean bright minimalist 2026 men's barbershop in Beijing Sanlitun China with sleek wood and modern mirrors, welcoming Chinese barber in clean dark apron smiling naturally beside a classic barber chair while seated clients relax in background",
            "ru": "bright warm contemporary 2026 men's barbershop near Tverskaya in Moscow Russia with classic leather chairs and tall street windows, friendly Russian barber in clean apron smiling naturally beside a barber chair with customers waiting in background",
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
            "Dynamic editorial culinary street-level photograph where an attentive server gently places "
            "steaming traditional local dishes onto a lively sunlit table shared by smiling diners beside occupied background tables "
            "(never empty vacant chairs), alongside vibrant sauces, fresh herbs and chilled colorful drinks with condensation"
        ),
        detalhes_culturais={
            "ar": "sunlit lively Dubai Emirati courtyard terrace overlooking palm trees and soft-focus Dubai skyscrapers with happy diners seated around tables in background bokeh, smiling server gently setting down a warm copper platter of golden spiced grilled shawarma flatbread, crimson sumac onions, creamy pistachio-topped hummus, crispy herb falafel with rising warm aroma and a tall frosted glass of emerald mint-lemonade with chilled condensation droplets beside seated customer",
            "zh": "bustling lively authentic Beijing hutong eatery filled with welcoming dining guests chatting at surrounding wooden tables in soft focus with red courtyard lantern and grey tiled roof eaves blurred outside, smiling server setting down a bamboo steamer emitting delicate wisps of hot steam over translucent juicy xiaolongbao soup dumplings beside amber chili-oil hand-pulled noodles and warm golden jasmine tea in porcelain cup",
            "ru": "warm lively sunlit Moscow corner bistro with friendly guests conversing at neighboring cozy tables out frosted historic window overlooking birch trees, attentive Russian server setting down a glazed ceramic bowl of deep crimson borscht crowned with cool white smetana sour cream and fresh green dill beside golden crusty pirozhki pastries and steaming ruby berry mors infusion",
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
            "Contemporary 2026 specialty coffee bar in a busy modern city-center, sleek espresso counter with "
            "a modern chrome espresso machine, barista in a clean apron serving customers seated at the bar counter "
            "and at nearby tables (always people being served, never empty seats), placing or pouring freshly brewed "
            "deep dark-brown espresso coffee with natural hazelnut crema into a ceramic cup, clearly visible wisps of "
            "hot steam rising from the cup, realistic true coffee color (dark brown, not golden or amber), "
            "modern minimalist interior with warm wood, concrete and glass"
        ),
        detalhes_culturais={
            "ar": "ultra-modern 2026 specialty coffee bar in Downtown Dubai UAE near Dubai Mall, Emirati and international customers in modern casual clothes sitting at a marble bar counter and nearby tables, barista serving a steaming dark-brown flat white and espresso to a smiling customer at the counter, floor-to-ceiling glass windows with the Burj Khalifa and modern Dubai towers softly blurred outside",
            "zh": "ultra-modern 2026 specialty coffee bar in Beijing Sanlitun / Guomao CBD China, young Chinese customers in modern casual clothes sitting at a sleek wooden bar counter and nearby tables with laptops and phones, Chinese barista serving a steaming dark-brown americano and espresso to a smiling customer at the counter, large glass windows with modern Beijing glass towers softly blurred outside",
            "ru": "ultra-modern 2026 specialty coffee bar in central Moscow Russia near Tverskaya / Moscow City, Russian customers in modern stylish coats sitting at a concrete-and-oak bar counter and nearby tables, Russian barista serving a steaming dark-brown cappuccino and espresso to a smiling customer at the counter, large glass windows with modern Moscow street and historic facades softly blurred outside",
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
            "Lively modern craft burger bistro counter bustling with friendly customers seated in background bokeh, smiling server in clean apron placing down "
            "a tray to seated customer with juicy grilled gourmet burger showing glossy melted cheddar and crispy golden fries "
            "beside a chilled foaming amber soda glass with condensation"
        ),
        detalhes_culturais={
            "ar": "bright urban gourmet halal burger counter in Dubai City Walk UAE with warm sandstone tiles, cheerful diners seated at nearby outdoor tables and palm terrace light, upbeat staff serving toasted sesame-brioche seared beef burger, golden spiced fries and sweating chilled citrus soda",
            "zh": "trendy lively contemporary gourmet burger kitchen in Beijing Chaoyang China filled with relaxed customers chatting at warm glowing tables, friendly cashier placing crispy artisan burger combo and cold iced beverage onto wooden tray",
            "ru": "modern warm brick-and-oak craft burger bistro in Moscow Russia bustling with cheerful guests seated around rustic tables, server placing hot juicy marbled burger with melted cheese gloss, golden fries and frosted amber glass for waiting customer",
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
            "Warm bustling sit-down fine restaurant scene beside panoramic windows with smiling seated guests dining around foreground and background tables (no empty vacant tables), "
            "attentive waiter gracefully serving freshly cooked steaming gourmet plates and pouring shimmering golden celebratory champagne into tall crystal flute glass beside white-linen table"
        ),
        detalhes_culturais={
            "ar": "upscale lively golden-hour waterfront restaurant in Dubai Marina UAE with happy diners seated around candlelit linen tables overlooking softly glowing yachts and skyline through tall glass windows, attentive uniformed waiter gently pouring shimmering golden non-alcoholic date-and-apple sparkling champagne mocktail with fine rising bubbles for seated guest beside steaming saffron seafood grilled platter and warm brass lantern accents",
            "zh": "refined lively golden-hour fine dining restaurant with guests smiling at seated white-linen tables overlooking Beijing China Guomao skyline and warm glowing lanterns outside panoramic window bokeh, graceful Chinese server setting down glistening roasted duck and emerald greens platter with delicate rising warmth beside gleaming crystal flutes of sparkling golden drink",
            "ru": "refined bustling late-afternoon fine restaurant in central Moscow Russia with seated guests enjoying conversation at neighboring white-linen tables overlooking classic historic arched avenue and golden onion-domed cathedral silhouette outside tall draped windows, glowing brass chandelier bokeh, poised waiter gracefully pouring shimmering golden effervescent champagne into slender fluted crystal glass beside seated diner and steaming roasted filet plate",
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
            "Vibrant golden-twilight urban leisure promenade with illuminated fountain plaza, "
            "friends strolling past warm theater glow and lively waterfront cafe ambiance"
        ),
        detalhes_culturais={
            "ar": "golden-blue twilight waterfront leisure promenade in Dubai Downtown UAE with warm palm uplighting, dancing fountain mist reflections and iconic glowing skyline in soft bokeh",
            "zh": "lively golden-evening cultural plaza in Beijing China with warm glowing red lanterns, sparkling pool fountain and modern cultural pavilion silhouettes in soft focus",
            "ru": "scenic golden-twilight cultural boulevard near Bolshoi and Gorky Park in Moscow Russia with warm amber streetlamps, classical facade arches and relaxed strollers",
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
            "Lively sunlit botanical zoological park walkway bustling with life, a cheerful uniformed zookeeper "
            "standing beside lush open-air wildlife enclosures where recognizable animals are clearly visible being "
            "safely fed greens by delighted children and families while other park visitors enjoy snacks and cold drinks nearby"
        ),
        detalhes_culturais={
            "ar": "sunlit vibrant Dubai Safari Park UAE walkway framed by date palms and warm sandstone paths, cheerful uniformed zookeeper smiling beside a lush savanna terrace where tall giraffes lean down gently to eat fresh leaves offered by excited children and parents, with antelopes grazing behind and happy park visitors enjoying cold drinks and snacks at shaded benches nearby",
            "zh": "lush lively morning walkway inside Beijing Zoo China surrounded by green bamboo groves and stone garden bridges, cheerful uniformed zookeeper smiling beside an open natural enclosure where adorable giant pandas munch bamboo clearly visible as delighted children and families watch and enjoy snacks along shaded benches",
            "ru": "vibrant sunlit green courtyard walkway inside Moscow Zoo Russia surrounded by birch trees and natural enclosures, friendly uniformed zookeeper smiling beside a scenic habitat where giraffes and gentle deer eat greens offered safely by smiling children while families stroll and enjoy snacks nearby",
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
            "Joyful lively amusement theme park promenade at golden sunlight full of families and laughing children "
            "playing and walking past colorful rides, carousel lights and a towering glowing Ferris wheel in background, "
            "friendly uniformed park attendant welcoming visitors in relaxed natural pose"
        ),
        detalhes_culturais={
            "ar": "vibrant golden-twilight waterfront theme park promenade in Dubai UAE with happy children playing and families strolling beneath palm lights beside a colorful carousel and giant illuminated Ferris wheel over coastal skyline",
            "zh": "bright lively theme park plaza in Beijing China under clear blue afternoon sky with laughing children and families enjoying colorful rides, balloons, roller coaster loops and a towering Ferris wheel in background",
            "ru": "cheerful sunlit modern amusement park promenade in Moscow Russia at golden hour with joyful children playing and strolling with parents beside bright rides and a tall lit Ferris wheel rising above lush birch treetops",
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
            "Street-level candid view of an open rear passenger taxi door along an iconic city boulevard, "
            "friendly taxi driver glancing back warmly from driver's seat ready to depart"
        ),
        detalhes_culturais={
            "ar": "cream-beige Dubai city taxi sedan with red roof accent parked beside sunny palm boulevard with futuristic Sheikh Zayed skyscrapers softly blurred ahead, polite taxi driver smiling inside cab",
            "zh": "iconic teal-and-gold Beijing city taxi parked neatly on broad tree-lined Chang'an avenue with subtle Beijing skyline and red courtyard wall blurred behind, friendly Chinese cab driver turning warmly",
            "ru": "clean yellow Moscow city taxi parked along a wide paved daylight avenue overlooking classic Moscow historic buildings and golden dome silhouettes in soft bokeh, friendly Russian driver glancing back politely",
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
            "Inspiring sunlit iconic destination landmark panoramic scene framed cleanly with local "
            "waterfront, traditional architecture or historic skyline in golden travel light"
        ),
        detalhes_culturais={
            "ar": "breathtaking golden-hour panoramic waterfront of Dubai Creek and Downtown Dubai UAE showing turquoise-gold water rippling softly behind a traditional wooden abra boat, sunlit desert date palms in foreground and iconic towering Burj Khalifa skyline silhouette gleaming cleanly in warm Arabian sunlight",
            "zh": "panoramic crisp sunlit landmark view in Beijing China overlooking iconic crimson-walled Chinese imperial palace pavilion with upturned golden-glazed roof tiles beside tranquil reflecting moat, emerald weeping willow trees and serene blue afternoon sky",
            "ru": "sweeping golden-morning landmark view across the calm Moskva river embankment in central Moscow Russia framing colorful onion-domed historic cathedrals, stone bridge arches and classical Kremlin fortress brick towers gleaming cleanly under clear crisp light",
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
            "ar": "grand sunlit Dubai UAE international airport terminal with soaring palm columns, gleaming travertine floor and smiling check-in agent",
            "zh": "huge sunlit modern Beijing China international airport concourse with soaring curved roof ribs and helpful airline agent",
            "ru": "sleek bright Moscow Russia international airport departure hall, friendly airline clerk politely handing boarding folder",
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
            "Friendly local pedestrian in casual city attire gesturing helpfully down a sunny "
            "landmark sidewalk while guiding a traveler with a daypack"
        ),
        detalhes_culturais={
            "ar": "friendly Dubai UAE resident gesturing warmly down a sunlit palm promenade overlooking blurred modern Arabian tram and skyline",
            "zh": "helpful Beijing China local smiling on a clean wide avenue lined with golden ginkgo trees beside historic grey courtyard walls in soft bokeh",
            "ru": "kind Moscow Russia pedestrian in smart wool coat pointing cheerfully down a sunlit historic boulevard with classic facade domes softly blurred behind",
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
            "Warm five-star boutique hotel reception desk, welcoming concierge in tailored suit "
            "handing over keycard folder beside chilled welcome glass and floral display"
        ),
        detalhes_culturais={
            "ar": "serene five-star Dubai UAE resort hotel lobby with glowing Arabian marble arches, brass lanterns and warm concierge offering welcoming glass and room keycard",
            "zh": "elegant contemporary Beijing China hotel reception atrium with serene stone water feature, glowing warm wood screen and smiling clerk greeting guest",
            "ru": "refined classic Moscow Russia boutique hotel foyer with warm crystal chandeliers, polished marble desk and polite concierge welcoming arriving traveler",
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


_PROMPTS_JSON_CACHE: Dict[str, Dict[str, str]] = {}


def _carregar_prompts_json_idioma(idioma: IdiomaAlvo) -> Dict[str, str]:
    """Lê `prompt_en` por slug a partir de `documentation/prompts_imagens_content/` (fonte única)."""
    if idioma.codigo in _PROMPTS_JSON_CACHE:
        return _PROMPTS_JSON_CACHE[idioma.codigo]
    caminho_json = (
        ROOT_DIR
        / "documentation"
        / "prompts_imagens_content"
        / idioma.pasta_icons
        / f"prompts_{idioma.codigo}_{idioma.cidade_slug}.json"
    )
    mapa: Dict[str, str] = {}
    if caminho_json.exists():
        try:
            dados = json.loads(caminho_json.read_text(encoding="utf-8"))
            for item in dados.get("cenas") or []:
                slug = str(item.get("slug") or "").strip()
                prompt_en = str(item.get("prompt_en") or "").strip()
                if slug and prompt_en:
                    mapa[slug] = prompt_en
        except Exception:
            mapa = {}
    _PROMPTS_JSON_CACHE[idioma.codigo] = mapa
    return mapa


def montar_prompt_realista(cena: CenaBase, idioma: IdiomaAlvo) -> str:
    """Constrói o prompt culturalmente adaptado usando o catálogo regional de bairros/vestimentas reais."""
    mapa_json = _carregar_prompts_json_idioma(idioma)
    if cena.slug_en in mapa_json:
        return mapa_json[cena.slug_en]
    detalhe_local = cena.detalhes_culturais[idioma.codigo]
    return (
        f"{detalhe_local}. {cena.cena_base_en}, {idioma.cidade_en}, {idioma.ambiente_en}. "
        f"{ANTI_DISTORTION_SUFFIX}"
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


def gerar_imagem_via_nanobanana(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_NANOBANANA_MODEL,
    aspect_ratio: str = "3:4",
    session: Optional[Any] = None,
    timeout: float = 180.0,
) -> bytes:
    """Gera imagem com Nano Banana (Gemini image) via `models/{model}:generateContent`."""
    http = session or requests
    url = GEMINI_GENERATE_ENDPOINT_TEMPLATE.format(model=model)
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect_ratio},
        },
    }
    resp = http.post(url, headers=headers, json=payload, timeout=timeout)
    if resp.status_code == 429:
        raise RuntimeError("HTTP 429: cota do Nano Banana (Gemini API) esgotada; aguarde o reset ou ative faturamento.")
    if resp.status_code >= 400:
        raise RuntimeError(f"Erro HTTP {resp.status_code} na Gemini API (Nano Banana): {resp.text[:300]}")
    for cand in resp.json().get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    raise RuntimeError(f"Resposta do Nano Banana sem imagem: {resp.text[:250]}")


def gerar_imagem_via_replicate(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_REPLICATE_MODEL,
    aspect_ratio: str = "3:4",
    session: Optional[Any] = None,
    timeout: float = 180.0,
) -> bytes:
    """Gera imagem via Replicate API (`POST /v1/models/{model}/predictions`) com Prefer: wait."""
    http = session or requests
    url = REPLICATE_MODEL_ENDPOINT_TEMPLATE.format(model=model)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
    }
    payload = {
        "input": {
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "output_format": "jpg",
        }
    }
    resp = http.post(url, headers=headers, json=payload, timeout=timeout)
    if resp.status_code in (402, 429):
        raise RuntimeError(
            f"HTTP {resp.status_code}: cota ou saldo gratuito do Replicate atingido."
        )
    if resp.status_code >= 400:
        raise RuntimeError(
            f"Erro HTTP {resp.status_code} na Replicate API: {resp.text[:300]}"
        )
    body = resp.json()
    deadline = time.monotonic() + timeout
    while body.get("status") in ("starting", "processing") and (body.get("urls") or {}).get("get"):
        if time.monotonic() > deadline:
            raise RuntimeError("Timeout aguardando geração da imagem no Replicate.")
        time.sleep(1.5)
        poll_resp = http.get(
            body["urls"]["get"],
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30.0,
        )
        poll_resp.raise_for_status()
        body = poll_resp.json()
    if body.get("status") == "failed":
        raise RuntimeError(f"Replicate falhou: {body.get('error') or 'erro desconhecido'}")
    output = body.get("output")
    img_url = output[0] if isinstance(output, list) and output else (output if isinstance(output, str) else "")
    if not img_url:
        raise RuntimeError(f"Resposta do Replicate sem URL de saída: {str(body)[:250]}")
    img_resp = http.get(img_url, timeout=timeout)
    if img_resp.status_code >= 400:
        raise RuntimeError(f"Falha ao baixar imagem do Replicate ({img_resp.status_code}).")
    return img_resp.content


def gerar_imagem_via_cloudflare(
    prompt: str,
    api_token: str,
    account_id: str,
    model: str = DEFAULT_CLOUDFLARE_MODEL,
    steps: int = DEFAULT_CLOUDFLARE_STEPS,
    width: int = DEFAULT_CLOUDFLARE_WIDTH,
    height: int = DEFAULT_CLOUDFLARE_HEIGHT,
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    session: Optional[Any] = None,
    timeout: float = 180.0,
) -> bytes:
    """Gera imagem via Cloudflare Workers AI REST API (Phoenix 1.0, Lucid Origin, FLUX.1/FLUX.2)."""
    if not account_id or not api_token:
        raise RuntimeError(
            "Credenciais CF_ACCOUNT_ID e CF_API_TOKEN são obrigatórias para Cloudflare Workers AI."
        )
    http = session or requests
    url = CLOUDFLARE_AI_ENDPOINT_TEMPLATE.format(account_id=account_id, model=model)
    headers = {"Authorization": f"Bearer {api_token}"}

    if "flux-2" in model:
        files = {
            "prompt": (None, prompt),
            "width": (None, str(width)),
            "height": (None, str(height)),
        }
        resp = http.post(url, headers=headers, files=files, timeout=timeout)
    elif "flux-1-schnell" in model:
        headers["Content-Type"] = "application/json"
        payload = {"prompt": prompt, "steps": max(1, min(8, int(steps)))}
        resp = http.post(url, headers=headers, json=payload, timeout=timeout)
    elif "lucid-origin" in model:
        headers["Content-Type"] = "application/json"
        payload = {
            "prompt": prompt,
            "width": int(width),
            "height": int(height),
            "steps": max(1, min(40, int(steps))),
            "guidance": 4.5,
        }
        resp = http.post(url, headers=headers, json=payload, timeout=timeout)
    else:
        # @cf/leonardo/phoenix-1.0 e modelos compativeis com negative_prompt + retrato 2:3
        headers["Content-Type"] = "application/json"
        payload = {
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": int(width),
            "height": int(height),
            "num_steps": max(1, min(50, int(steps))),
            "guidance": 4.5,
        }
        resp = http.post(url, headers=headers, json=payload, timeout=timeout)
    if resp.status_code == 429:
        raise ErroLimiteCotaDiaria(
            "HTTP 429: cota gratuita diária (10.000 neurons/dia) da Cloudflare Workers AI atingida."
        )
    if resp.status_code >= 400:
        texto_err = (resp.text or "")[:300]
        if any(k in texto_err.lower() for k in ("429", "quota", "rate limit", "neurons")):
            raise ErroLimiteCotaDiaria(
                f"Limite de cota na Cloudflare Workers AI (HTTP {resp.status_code}): {texto_err}"
            )
        raise RuntimeError(
            f"Erro HTTP {resp.status_code} na Cloudflare Workers AI: {texto_err}"
        )

    content_type = (getattr(resp, "headers", None) or {}).get("Content-Type", "").lower()
    if content_type.startswith("image/"):
        return resp.content

    body = resp.json()
    if body.get("success") is False:
        erros_txt = str(body.get("errors") or body)[:300]
        if any(k in erros_txt.lower() for k in ("429", "quota", "rate limit", "neurons")):
            raise ErroLimiteCotaDiaria(f"Limite Cloudflare Workers AI: {erros_txt}")
        raise RuntimeError(f"Cloudflare Workers AI retornou erro: {erros_txt}")

    result = body.get("result")
    if isinstance(result, dict) and result.get("image"):
        return base64.b64decode(result["image"])
    if isinstance(body.get("image"), str):
        return base64.b64decode(body["image"])
    raise RuntimeError(f"Resposta inesperada da Cloudflare Workers AI: {str(body)[:250]}")


def _chamar_provedor_imagem(
    provedor: str,
    prompt: str,
    api_key: str,
    modelo: str,
    *,
    cf_account_id: str = "",
    cf_steps: int = DEFAULT_CLOUDFLARE_STEPS,
) -> bytes:
    """Despacha geração de imagem para o provedor configurado."""
    if provedor == "cloudflare":
        acct = cf_account_id or ler_chave_env("CF_ACCOUNT_ID")
        return gerar_imagem_via_cloudflare(
            prompt,
            api_token=api_key,
            account_id=acct,
            model=modelo,
            steps=cf_steps,
        )
    if provedor == "nanogpt":
        return gerar_imagem_via_nanogpt(prompt, api_key=api_key, model=modelo)
    if provedor == "google":
        return gerar_imagem_via_google_imagen(prompt, api_key=api_key, model=modelo)
    if provedor == "nanobanana":
        return gerar_imagem_via_nanobanana(prompt, api_key=api_key, model=modelo)
    if provedor == "replicate":
        return gerar_imagem_via_replicate(prompt, api_key=api_key, model=modelo)
    raise ValueError(f"Provedor inválido: {provedor!r}")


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


def agrupar_em_lotes(itens: List[Dict[str, Any]], tamanho_lote: int = 10) -> List[List[Dict[str, Any]]]:
    """Divide uma lista de cenas em lotes sequenciais (ex.: 10 em 10 para geração manual no Flow)."""
    passo = max(1, int(tamanho_lote))
    return [itens[idx : idx + passo] for idx in range(0, len(itens), passo)]


def resumir_status_assets(formato: str = "jpg", idiomas: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Verifica quantos dos 135 destinos já existem em `assets/icons/` e quais excedem 150 KB."""
    itens = construir_catalogo_completo(idiomas=idiomas, formato=formato)
    existentes: List[Dict[str, Any]] = []
    pendentes: List[Dict[str, Any]] = []
    acima_limite: List[Dict[str, Any]] = []
    for item in itens:
        destino = Path(item["caminho_absoluto"])
        if destino.exists() and destino.stat().st_size > 0:
            kb = round(destino.stat().st_size / 1024.0, 1)
            info = {**item, "tamanho_kb": kb}
            existentes.append(info)
            if destino.stat().st_size > TARGET_MAX_BYTES:
                acima_limite.append(info)
        else:
            pendentes.append(item)
    return {
        "total": len(itens),
        "existentes": len(existentes),
        "pendentes": len(pendentes),
        "acima_150kb": len(acima_limite),
        "itens_existentes": existentes,
        "itens_acima_150kb": acima_limite,
    }


def otimizar_assets_existentes(
    formato: str = "jpg",
    idiomas: Optional[Iterable[str]] = None,
    apenas_maiores_kb: int = 150,
) -> Dict[str, int]:
    """Recomprime assets já salvos (ex.: baixados manualmente do Flow) para <=1080px e <150 KB."""
    if Image is None:
        raise RuntimeError("Pillow (PIL) não disponível neste interpretador Python.")
    itens = construir_catalogo_completo(idiomas=idiomas, formato=formato)
    otimizados = 0
    pulados = 0
    for item in itens:
        destino = Path(item["caminho_absoluto"])
        if not destino.exists() or destino.stat().st_size == 0:
            continue
        if destino.stat().st_size <= apenas_maiores_kb * 1024:
            with Image.open(destino) as img:
                if max(img.size) <= MAX_IMAGE_SIDE_PX:
                    pulados += 1
                    continue
        raw = destino.read_bytes()
        novo_tam, _ = otimizar_e_salvar_imagem(raw, destino, formato=formato)
        otimizados += 1
        print(f"[OTIMIZADO] {item['caminho_relativo']} -> {novo_tam / 1024:.1f} KB")
    return {"otimizados": otimizados, "pulados": pulados}


def gerar_documento_catalogo(
    output_path: Path = DEFAULT_DOC_PATH,
    formato: str = "jpg",
    tamanho_lote: int = 10,
) -> Path:
    """Escreve o plano completo + todos os 135 prompts organizados em lotes de 10 em 10."""
    catalogo = construir_catalogo_completo(formato=formato)
    por_idioma: Dict[str, List[Dict[str, Any]]] = {"ar": [], "zh": [], "ru": []}
    for item in catalogo:
        por_idioma[item["idioma"]].append(item)

    linhas: List[str] = [
        "# MÉDIO PRAZO — Plano Completo das 135 Imagens Realistas & Expansão do `constants/content.ts` (`ar`, `zh`, `ru`)",
        "",
        "> **Estratégia sem desperdício de créditos:** faça primeiro a checagem visual das imagens-teste em `assets/icons/` e depois gere manualmente no Google Flow **de 10 em 10** (ou use `--imprimir-lote <N> --idioma <ar|zh|ru>` no script). Após baixar cada lote de 10 imagens do Flow para os caminhos listados, rode `--otimizar-existentes` para garantir `<= 1080px` e `< 150 KB` antes de ligar em `constants/content.ts`!",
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
        "| **Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`)** | **`$0,00` (até `10.000 neurons/dia`)** | **Sim (`--provedor cloudflare --executar`)** | Zero bloqueio · Parada segura em `HTTP 429` + Pillow `<150KB` | **Padrão gratuito recomendado (`--amostras 3` primeiro)** |",
        "| **Nano Banana Integrado (`image-generator` no chat)** | **Incluído no plano IDE** *(consome cota Antigravity)* | Parcial *(lotes curados no chat + compressão automática)* | Zero bloqueio · **Inspeção visual imediata** | Ideal para amostras-piloto e lotes curados com checagem visual |",
        "| **Google Flow PRO (Manual `10 em 10`)** | **`$0,00` extra** *(usa créditos Flow PRO)* | Não *(copiar/colar com `--imprimir-lote`)* | Zero bloqueio · Qualidade Imagen excelente | **Alternativa manual $0 extra (`--imprimir-lote` + `--otimizar-existentes`)** |",
        "| **Replicate (`black-forest-labs/flux-schnell`)** | **~`$0,40` USD** *(ou cota inicial gratuita)* | **Sim (`--provedor replicate --executar`)** | Zero bloqueio · Reserva automática (`--fallback replicate`) | Boa reserva automática caso acabe a cota diária |",
        "| **NanoGPT API (`Seedream` / `Nano Banana 3`)** | **~`$3,27 – $4,30` USD** | **Sim (`--provedor nanogpt --executar`)** | Zero bloqueio · Otimização automática `<150KB` | Opcional se houver saldo NanoGPT |",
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
        "5. **Ambientes vivos (sempre pessoas ao redor, nunca mesas vazias):** cafés, restaurantes e lanchonetes priorizam clientes reais conversando nas mesas ao redor (em *bokeh* natural) e o atendente/barista servindo na hora, transmitindo sensação de lugar autêntico e movimentado.",
        "6. **Áreas centrais modernas e bairros turísticos famosos:** todas as cenas (restaurantes, barbearias, fachadas de lojas, hotéis e ruas) priorizam o centro moderno e pontos turísticos icônicos de Dubai, Pequim e Moscou.",
        "",
        "---",
        "",
        "## 3. Comandos Prontos do Script (Rodar Só Após Concluir `2066..6080`)",
        "",
        "```powershell",
        "# 1. Simulação 100% grátis (custo $0,00) conferindo os 135 destinos em assets/icons:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --dry-run",
        "",
        "# 2. Gerar 3 amostras balanceadas (1 Dubai, 1 Pequim, 1 Moscou) via Cloudflare Workers AI (GRÁTIS):",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --amostras 3 --executar",
        "",
        "# 3. Após aprovar as amostras, gerar o restante via Cloudflare Workers AI (pula existentes e para com segurança em HTTP 429):",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --executar",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --idioma zh --executar",
        "",
        "# 4. Alternativa paga/reserva (NanoGPT / Nano Banana / Replicate):",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --provedor nanogpt --modelo nano-banana-3 --fallback replicate --idioma ar --inicio 1 --limite 10 --executar",
        "",
        "# 5. Fluxo Manual / Download Manual (10 em 10 no Google Flow, custo $0 extra):",
        "#    a) Exibir exatamente 10 prompts prontos para copiar no terminal (ex.: Lote 1 de ar = cenas 01..10):",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --idioma ar --imprimir-lote 1 --tamanho-lote 10",
        "",
        "#    b) Conferir progresso e quais assets já estão salvos em assets/icons/:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --status",
        "",
        "#    c) Recomprimir arquivos salvos manualmente do Flow para <= 1080px e < 150 KB:",
        "h:\\FluentliV2\\Fluentli_Automacao\\.venv\\Scripts\\python.exe h:\\FluentliV2\\Fluentli_Automacao\\gerar_imagens_content.py --otimizar-existentes",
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
        lotes = agrupar_em_lotes(por_idioma[codigo], tamanho_lote=tamanho_lote)
        for idx_lote, grupo in enumerate(lotes, start=1):
            ini = grupo[0]["numero_cena"]
            fim = grupo[-1]["numero_cena"]
            linhas.append(f"#### Lote Manual {idx_lote:02d}/{len(lotes):02d} — Cenas `{ini:02d}..{fim:02d}`")
            linhas.append("")
            for item in grupo:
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


def selecionar_amostras_balanceadas(
    itens: List[Dict[str, Any]],
    quantidade: int,
    *,
    inicio: int = 1,
    sobrescrever: bool = False,
) -> List[Dict[str, Any]]:
    """Seleciona N itens pendentes distribuídos igualmente entre os idiomas (round-robin)."""
    qtd = max(0, int(quantidade))
    if qtd == 0:
        return []
    filas: Dict[str, List[Dict[str, Any]]] = {}
    ordem_idiomas: List[str] = []
    for it in itens:
        if it["numero_cena"] < inicio:
            continue
        destino = Path(it["caminho_absoluto"])
        if destino.exists() and destino.stat().st_size > 0 and not sobrescrever:
            continue
        cod = it["idioma"]
        if cod not in filas:
            filas[cod] = []
            ordem_idiomas.append(cod)
        filas[cod].append(it)

    escolhidos: List[Dict[str, Any]] = []
    while len(escolhidos) < qtd and any(filas.values()):
        for cod in ordem_idiomas:
            if filas[cod] and len(escolhidos) < qtd:
                escolhidos.append(filas[cod].pop(0))
    return escolhidos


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
    fallback_provedor: Optional[str] = None,
    fallback_modelo: str = "",
    fallback_api_key: str = "",
    fallback_fn: Optional[Callable[[str], bytes]] = None,
    amostras: Optional[int] = None,
    cf_account_id: str = "",
    cf_steps: int = DEFAULT_CLOUDFLARE_STEPS,
) -> Dict[str, Any]:
    """Executa simulação (`dry-run`) ou geração real via API oficial com retomada idempotente."""
    if amostras is not None:
        selecionados = selecionar_amostras_balanceadas(
            itens,
            amostras,
            inicio=inicio,
            sobrescrever=sobrescrever,
        )
    else:
        selecionados = [it for it in itens if it["numero_cena"] >= inicio]
        if limite is not None:
            selecionados = selecionados[: max(0, limite)]

    geradas = 0
    geradas_fallback = 0
    puladas = 0
    simuladas = 0
    otimizadas_pil = 0
    bytes_totais = 0
    interrompido_por_cota = False
    proxima_cena_pendente = ""
    arquivos_gerados: List[str] = []

    for idx, item in enumerate(selecionados, start=1):
        destino = Path(item["caminho_absoluto"])
        if destino.exists() and destino.stat().st_size > 0 and not sobrescrever:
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

        try:
            if gerador_fn is not None:
                raw_bytes = gerador_fn(item["prompt"])
            else:
                raw_bytes = _chamar_provedor_imagem(
                    provedor,
                    item["prompt"],
                    api_key,
                    modelo,
                    cf_account_id=cf_account_id,
                    cf_steps=cf_steps,
                )
        except Exception as erro_principal:
            pode_fallback = bool(fallback_fn is not None or (fallback_provedor and fallback_api_key))
            if not pode_fallback:
                if isinstance(erro_principal, ErroLimiteCotaDiaria):
                    interrompido_por_cota = True
                    proxima_cena_pendente = item["caminho_relativo"]
                    print(
                        f"[LIMITE DIÁRIO 429] {erro_principal}\n"
                        f"  Progresso preservado com segurança: {geradas} geradas, {puladas} puladas. "
                        f"Retome depois (próxima cena: {proxima_cena_pendente})."
                    )
                    break
                raise
            print(
                f"[FALLBACK -> {fallback_provedor or 'reserva'}] "
                f"{item['caminho_relativo']} ({erro_principal})"
            )
            try:
                if fallback_fn is not None:
                    raw_bytes = fallback_fn(item["prompt"])
                else:
                    modelo_fb = fallback_modelo or _modelo_padrao_provedor(fallback_provedor or "")
                    raw_bytes = _chamar_provedor_imagem(
                        fallback_provedor or "",
                        item["prompt"],
                        fallback_api_key,
                        modelo_fb,
                        cf_account_id=cf_account_id,
                        cf_steps=cf_steps,
                    )
            except ErroLimiteCotaDiaria as erro_fb:
                interrompido_por_cota = True
                proxima_cena_pendente = item["caminho_relativo"]
                print(
                    f"[LIMITE DIÁRIO 429 NO FALLBACK] {erro_fb}\n"
                    f"  Progresso preservado com segurança: {geradas} geradas, {puladas} puladas."
                )
                break
            geradas_fallback += 1

        tamanho, usou_pil = otimizar_e_salvar_imagem(raw_bytes, destino, formato=formato)
        geradas += 1
        bytes_totais += tamanho
        arquivos_gerados.append(item["caminho_relativo"])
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
        "geradas_fallback": geradas_fallback,
        "puladas": puladas,
        "otimizadas_pil": otimizadas_pil,
        "bytes_totais": bytes_totais,
        "pil_disponivel": Image is not None,
        "interrompido_por_cota": interrompido_por_cota,
        "proxima_cena_pendente": proxima_cena_pendente,
        "arquivos_gerados": arquivos_gerados,
    }


def _modelo_padrao_provedor(provedor: str) -> str:
    return {
        "cloudflare": DEFAULT_CLOUDFLARE_MODEL,
        "nanogpt": DEFAULT_NANOGPT_MODEL,
        "google": DEFAULT_GOOGLE_MODEL,
        "nanobanana": DEFAULT_NANOBANANA_MODEL,
        "replicate": DEFAULT_REPLICATE_MODEL,
    }[provedor]


def _resolver_chave_provedor(provedor: str) -> tuple[str, str]:
    """Retorna `(nome_env_esperado, valor_chave)` para o provedor escolhido."""
    if provedor == "cloudflare":
        acct = ler_chave_env("CF_ACCOUNT_ID")
        token = ler_chave_env("CF_API_TOKEN")
        if not acct:
            return "CF_ACCOUNT_ID", ""
        return "CF_API_TOKEN", token
    if provedor == "nanogpt":
        return "NANOGPT_API_KEY", ler_chave_env("NANOGPT_API_KEY")
    if provedor == "replicate":
        return "REPLICATE_API_TOKEN", ler_chave_env("REPLICATE_API_TOKEN")
    chave = ler_chave_env("GEMINI_API_KEY") or ler_chave_env("GOOGLE_API_KEY")
    return "GEMINI_API_KEY", chave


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
        choices=["cloudflare", "nanogpt", "google", "nanobanana", "replicate"],
        default="cloudflare",
        help="API principal com --executar: cloudflare (padrão gratuito), nanogpt, nanobanana, replicate ou google.",
    )
    parser.add_argument(
        "--modelo",
        default="",
        help="Slug do modelo principal (padrão Cloudflare: @cf/black-forest-labs/flux-1-schnell).",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=DEFAULT_CLOUDFLARE_STEPS,
        help="Passos de difusão no Cloudflare flux-1-schnell (1..8, padrão: 8).",
    )
    parser.add_argument(
        "--amostras",
        type=int,
        default=None,
        help="Gera apenas N amostras pendentes distribuídas entre idiomas (ex.: --amostras 3 = 1 ar, 1 zh, 1 ru).",
    )
    parser.add_argument(
        "--fallback",
        choices=["nenhum", "cloudflare", "replicate", "nanogpt", "nanobanana"],
        default="nenhum",
        help="Provedor reserva automático caso o principal falhe/esgote saldo ou cota.",
    )
    parser.add_argument(
        "--modelo-reserva",
        default="",
        help="Modelo opcional do provedor reserva (padrão do Replicate: black-forest-labs/flux-schnell).",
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
    parser.add_argument(
        "--imprimir-lote",
        type=int,
        default=None,
        help="Imprime no terminal apenas o lote manual N (ex.: 1..5) de 10 em 10 prompts por idioma.",
    )
    parser.add_argument(
        "--tamanho-lote",
        type=int,
        default=10,
        help="Quantidade de prompts por lote manual ao usar --imprimir-lote (padrão: 10).",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Mostra quantos dos 135 assets já existem em assets/icons/ e quais ultrapassam 150 KB.",
    )
    parser.add_argument(
        "--otimizar-existentes",
        action="store_true",
        help="Comprime assets já salvos (ex.: baixados manualmente do Flow) para <= 1080px e < 150 KB.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    validacao = validar_catalogo_completo()
    if not validacao["valido"]:
        raise RuntimeError(f"Catálogo inválido: {validacao}")

    idiomas_filtro = ["ar", "zh", "ru"] if args.idioma == "todos" else [args.idioma]

    if args.export_prompts:
        out = gerar_documento_catalogo(
            Path(args.saida_doc),
            formato=args.formato,
            tamanho_lote=args.tamanho_lote,
        )
        print(f"CATALOGO_EXPORTADO: {out} ({validacao['total_imagens']} prompts)")
        return 0

    if args.status:
        resumo_status = resumir_status_assets(formato=args.formato, idiomas=idiomas_filtro)
        print(
            f"STATUS_ASSETS: total={resumo_status['total']} | "
            f"existentes={resumo_status['existentes']} | "
            f"pendentes={resumo_status['pendentes']} | "
            f"acima_150kb={resumo_status['acima_150kb']}"
        )
        for ex in resumo_status["itens_existentes"]:
            alerta = " [ACIMA 150KB]" if ex["tamanho_kb"] > 150 else ""
            print(f"  [OK] {ex['idioma']} #{ex['numero_cena']:02d} ({ex['tamanho_kb']} KB){alerta} -> assets/icons/{ex['caminho_relativo']}")
        return 0

    if args.otimizar_existentes:
        res_opt = otimizar_assets_existentes(formato=args.formato, idiomas=idiomas_filtro)
        print(f"OTIMIZACAO_CONCLUIDA: {json.dumps(res_opt, ensure_ascii=False)}")
        return 0

    if args.imprimir_lote is not None:
        if args.imprimir_lote < 1:
            raise ValueError("--imprimir-lote precisa ser >= 1.")
        for codigo in idiomas_filtro:
            itens_lang = construir_catalogo_completo(idiomas=[codigo], formato=args.formato)
            lotes = agrupar_em_lotes(itens_lang, tamanho_lote=args.tamanho_lote)
            if args.imprimir_lote > len(lotes):
                raise ValueError(
                    f"Lote {args.imprimir_lote} fora do intervalo para {codigo} (1..{len(lotes)})."
                )
            grupo = lotes[args.imprimir_lote - 1]
            print(f"=== {codigo.upper()} | LOTE {args.imprimir_lote}/{len(lotes)} (Cenas {grupo[0]['numero_cena']:02d}..{grupo[-1]['numero_cena']:02d}) ===")
            for it in grupo:
                existe = "OK" if Path(it["caminho_absoluto"]).exists() else "PENDENTE"
                print(f"[{it['numero_cena']:02d}/45 | {existe}] {it['titulo_pt']}")
                print(f"Salvar em: assets/icons/{it['caminho_relativo']}")
                print(f"Prompt: {it['prompt']}\n")
        return 0

    if args.listar_modelos:
        key = ler_chave_env("NANOGPT_API_KEY")
        modelos = listar_modelos_nanogpt(key)
        print(json.dumps(modelos[:25], ensure_ascii=False, indent=2))
        return 0

    itens = construir_catalogo_completo(idiomas=idiomas_filtro, formato=args.formato)

    api_key = ""
    modelo = args.modelo or _modelo_padrao_provedor(args.provedor)
    fallback_provedor = None if args.fallback == "nenhum" else args.fallback
    fallback_modelo = (
        args.modelo_reserva or (_modelo_padrao_provedor(fallback_provedor) if fallback_provedor else "")
    )
    fallback_api_key = ""
    if args.executar:
        env_var, api_key = _resolver_chave_provedor(args.provedor)
        if fallback_provedor:
            fb_env_var, fallback_api_key = _resolver_chave_provedor(fallback_provedor)
            if not fallback_api_key:
                print(
                    f"[AVISO] Provedor reserva {fallback_provedor} sem chave {fb_env_var} no .env; fallback desativado."
                )
                fallback_provedor = None
        if not api_key and not fallback_api_key:
            raise RuntimeError(
                f"Chave {env_var} não encontrada/ativa para executar o provedor {args.provedor}."
            )
        if not api_key and fallback_provedor:
            print(f"[INFO] Sem chave {env_var}; usando diretamente o provedor reserva {fallback_provedor}.")
            provedor_ativo = fallback_provedor
            modelo = fallback_modelo
            api_key = fallback_api_key
            fallback_provedor = None
        else:
            provedor_ativo = args.provedor
    else:
        provedor_ativo = args.provedor

    resumo = executar_lote(
        itens=itens,
        executar=bool(args.executar),
        provedor=provedor_ativo,
        modelo=modelo,
        api_key=api_key,
        formato=args.formato,
        limite=args.limite,
        inicio=args.inicio,
        atraso=args.atraso,
        sobrescrever=args.sobrescrever,
        fallback_provedor=fallback_provedor,
        fallback_modelo=fallback_modelo,
        fallback_api_key=fallback_api_key,
        amostras=args.amostras,
        cf_account_id=ler_chave_env("CF_ACCOUNT_ID"),
        cf_steps=args.steps,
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
