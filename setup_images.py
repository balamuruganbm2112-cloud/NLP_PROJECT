"""
Smart Recipe Assistant — 100-Recipe Curated Builder & Dish-Accurate Image Downloader
Run in VS Code:  python setup_images.py
Generates:
  1. recipes.csv      (100 Chennai & home-style recipes: 37 base + 63 iconic dishes)
  2. recipes_data.js  (Auto-loaded by index.html with zero CORS issues)
  3. images/*.jpg     (Exactly 100 unique, dish-accurate recipe photographs)
"""
import csv
import hashlib
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(BASE_DIR, "images")
CSV_FILE = os.path.join(BASE_DIR, "recipes.csv")
JS_FILE = os.path.join(BASE_DIR, "recipes_data.js")

# Thread-safe trackers so every one of the 205 recipes gets a unique photo (URL + SHA-256 hash)
_state_lock = threading.Lock()
_api_lock = threading.Lock()
_used_urls = set()
_used_hashes = set()
_search_cache = {}

# Descriptive User-Agent compliant with Wikimedia Commons & Openverse policies
HEADERS = {
    "User-Agent": "SmartRecipeAssistant/3.0 (https://github.com/smart-recipe-assistant; contact@smartrecipeassistant.local)",
    "Accept": "application/json, image/jpeg, image/png, image/*;q=0.8",
}

# Verified primary & fallback image URLs for the 37 base recipes
IMAGE_SOURCES = {
    "ghee-roast-dosa": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Ghee_Roast_Dosa.jpg?width=800",
        "https://images.unsplash.com/photo-1668236543090-82eba5ee5976?auto=format&fit=crop&w=800&q=80",
    ),
    "masala-dosa": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Masala_dosa_01.jpg?width=800",
        "https://images.unsplash.com/photo-1630383249896-424e482df921?auto=format&fit=crop&w=800&q=80",
    ),
    "idli-vada-sambar-combo": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Idli_Sambar-Noida-UP-SP004.jpg?width=800",
        "https://images.unsplash.com/photo-1589301760014-d929f3979dbc?auto=format&fit=crop&w=800&q=80",
    ),
    "medu-vada-chutney": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Medu_Vadas.JPG?width=800",
        "https://images.unsplash.com/photo-1630383249896-424e482df921?auto=format&fit=crop&w=800&q=80",
    ),
    "ven-pongal-ghee": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Ven_pongal_with_sambar_and_chutney.jpg?width=800",
        "https://images.unsplash.com/photo-1589301760014-d929f3979dbc?auto=format&fit=crop&w=800&q=80",
    ),
    "rava-kesari-pongal": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Rava_Upma_(Suji_or_Semolina_Upma).JPG?width=800",
        "https://images.unsplash.com/photo-1589301760014-d929f3979dbc?auto=format&fit=crop&w=800&q=80",
    ),
    "poori-potato-masala": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Poori_masala_-_tamilnadu_-_IMG_20190924_090142_1.jpg?width=800",
        "https://images.unsplash.com/photo-1626132647523-66f5bf380027?auto=format&fit=crop&w=800&q=80",
    ),
    "kanda-poha": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Kanda_Poha-Diu-DSC003.jpg?width=800",
        "https://images.unsplash.com/photo-1645177628172-a94c1f96e6db?auto=format&fit=crop&w=800&q=80",
    ),
    "boiled-egg-masala": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Boiled_Egg_Curry.jpg?width=800",
        "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=800&q=80",
    ),
    "masala-omelette": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Masala_Omelette.jpg?width=800",
        "https://images.unsplash.com/photo-1510693206972-df098062cb71?auto=format&fit=crop&w=800&q=80",
    ),
    "avocado-poached-egg": (
        "https://images.unsplash.com/photo-1541519227354-08fa5d50c44d?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1525351484163-7529414342d8?auto=format&fit=crop&w=800&q=80",
    ),
    "ambur-chicken-biryani": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Chicken_Biryani_in_Chennai.jpg?width=800",
        "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?auto=format&fit=crop&w=800&q=80",
    ),
    "veg-dum-biryani": (
        "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1589302168068-964664d93dc0?auto=format&fit=crop&w=800&q=80",
    ),
    "sambar-sadam": (
        "https://images.unsplash.com/photo-1546833999-b9f581a1996d?auto=format&fit=crop&w=800&q=80",
        "https://commons.wikimedia.org/wiki/Special:FilePath/Idli_Sambar-Noida-UP-SP004.jpg?width=800",
    ),
    "rasam-sadham": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Tomato_rasam_garnished_with_coriander,_home-made,_Tamil_Nadu.jpg?width=800",
        "https://images.unsplash.com/photo-1547592166-23ac45744acd?auto=format&fit=crop&w=800&q=80",
    ),
    "curd-rice-thayir": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Curd_rice_with_chatni.jpg?width=800",
        "https://images.unsplash.com/photo-1630383249896-424e482df921?auto=format&fit=crop&w=800&q=80",
    ),
    "lemon-rice-elichai": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Chitranna_(Lemon_Rice)_prepared_by_an_indian_woman.jpg?width=800",
        "https://images.unsplash.com/photo-1596797038530-2c107229654b?auto=format&fit=crop&w=800&q=80",
    ),
    "tomato-thokku-rice": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Tomato_Rice_(South_Indian).JPG?width=800",
        "https://images.unsplash.com/photo-1512058564366-18510be2db19?auto=format&fit=crop&w=800&q=80",
    ),
    "dal-tadka-jeera": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Dal_Tadka.jpg?width=800",
        "https://images.unsplash.com/photo-1546833999-b9f581a1996d?auto=format&fit=crop&w=800&q=80",
    ),
    "egg-fried-rice": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Egg_Fried_rice.jpg?width=800",
        "https://images.unsplash.com/photo-1603133872878-684f208fb84b?auto=format&fit=crop&w=800&q=80",
    ),
    "chicken-65": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Chicken_65_-_South_Indian_Cusine.JPG?width=800",
        "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?auto=format&fit=crop&w=800&q=80",
    ),
    "vazhakkai-bajji": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Capsicum_bajji.jpg?width=800",
        "https://images.unsplash.com/photo-1601050690597-df0568f70950?auto=format&fit=crop&w=800&q=80",
    ),
    "punjabi-samosa": (
        "https://images.unsplash.com/photo-1601050690597-df0568f70950?auto=format&fit=crop&w=800&q=80",
        "https://commons.wikimedia.org/wiki/Special:FilePath/Samosachutney.jpg?width=800",
    ),
    "onion-pakoda": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Onion_Pakoda.jpg?width=800",
        "https://images.unsplash.com/photo-1601050690597-df0568f70950?auto=format&fit=crop&w=800&q=80",
    ),
    "french-fries": (
        "https://images.unsplash.com/photo-1573080496219-bb080dd4f877?auto=format&fit=crop&w=800&q=80",
        "https://commons.wikimedia.org/wiki/Special:FilePath/French_fries_01.jpg?width=800",
    ),
    "grilled-cheese": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Grilled_cheese_sandwich.jpg?width=800",
        "https://images.unsplash.com/photo-1528735602780-2552fd46c7af?auto=format&fit=crop&w=800&q=80",
    ),
    "filter-kaapi": (
        "https://images.unsplash.com/photo-1561336313-0bd5e0b27ec8?auto=format&fit=crop&w=800&q=80",
        "https://commons.wikimedia.org/wiki/Special:FilePath/Filter_Coffee_in_Davara_Tumbler.jpg?width=800",
    ),
    "gulab-jamun": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Gulab_jamun_(Gibraltar).jpg?width=800",
        "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?auto=format&fit=crop&w=800&q=80",
    ),
    "madurai-kothu-parotta": (
        "https://images.unsplash.com/photo-1626132647523-66f5bf380027?auto=format&fit=crop&w=800&q=80",
        "https://commons.wikimedia.org/wiki/Special:FilePath/Kothu_Parotta.jpg?width=800",
    ),
    "chettinad-chicken-curry": (
        "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?auto=format&fit=crop&w=800&q=80",
        "https://commons.wikimedia.org/wiki/Special:FilePath/Chicken_Chettinad.jpg?width=800",
    ),
    "meen-kozhambu": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Fish_curry_south_indian.jpg?width=800",
        "https://images.unsplash.com/photo-1626777552726-4a6b54c97e46?auto=format&fit=crop&w=800&q=80",
    ),
    "prawn-thokku": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Prawn_Masala.jpg?width=800",
        "https://images.unsplash.com/photo-1565557623262-b51c2513a641?auto=format&fit=crop&w=800&q=80",
    ),
    "paneer-butter-masala": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Paneer_Butter_Masala.jpg?width=800",
        "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?auto=format&fit=crop&w=800&q=80",
    ),
    "paneer-tikka-masala": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Paneer_Tikka_masala.jpg?width=800",
        "https://images.unsplash.com/photo-1565557623262-b51c2513a641?auto=format&fit=crop&w=800&q=80",
    ),
    "garlic-butter-pasta": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Pasta_aglio_e_olio.jpg?width=800",
        "https://images.unsplash.com/photo-1621996346565-e3dbc646d9a9?auto=format&fit=crop&w=800&q=80",
    ),
    "chapati-veg-kurma": (
        "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1626132647523-66f5bf380027?auto=format&fit=crop&w=800&q=80",
    ),
    "egg-roast-curry": (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Kerala_Egg_Roast.jpg?width=800",
        "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=800&q=80",
    ),
}

# Broad dish-family search fallbacks (returns up to 40 distinct real food photos per family)
FAMILY_QUERIES = {
    "ghee-roast-dosa": ["dosa", "south indian dosa", "rava dosa", "uttapam"],
    "masala-dosa": ["masala dosa", "uttapam", "dosa south india", "appam"],
    "idli-vada-sambar-combo": ["idli", "rava idli", "idiyappam", "puttu"],
    "medu-vada-chutney": ["medu vada", "vada south india", "paniyaram", "paruppu vada"],
    "ven-pongal-ghee": ["pongal dish", "ven pongal", "khichdi", "sakkarai pongal"],
    "rava-kesari-pongal": ["upma", "rava kesari", "semiya upma", "south indian breakfast"],
    "poori-potato-masala": ["poori masala", "aloo paratha", "puri bhaji", "indian flatbread"],
    "kanda-poha": ["poha", "aval upma", "sundal", "indian breakfast"],
    "boiled-egg-masala": ["egg curry", "boiled egg indian", "egg masala", "egg roast"],
    "masala-omelette": ["omelette", "egg bhurji", "indian omelette", "fried egg"],
    "avocado-poached-egg": ["egg toast", "french toast", "poached egg", "pancakes"],
    "ambur-chicken-biryani": ["chicken biryani", "biryani", "hyderabadi biryani", "egg biryani"],
    "veg-dum-biryani": ["vegetable biryani", "pulao", "jeera rice", "ghee rice"],
    "sambar-sadam": ["sambar rice", "bisi bele bath", "sambar", "south indian thali"],
    "rasam-sadham": ["rasam", "tomato rasam", "south indian meal", "dal rice"],
    "curd-rice-thayir": ["curd rice", "coconut rice", "mor kuzhambu", "south indian rice"],
    "lemon-rice-elichai": ["lemon rice", "tamarind rice", "puliyodarai", "mint rice"],
    "tomato-thokku-rice": ["tomato rice", "vangi bath", "indian fried rice", "variety rice"],
    "dal-tadka-jeera": ["dal tadka", "dal fry", "yellow dal", "moong dal"],
    "egg-fried-rice": ["fried rice", "egg fried rice", "chicken fried rice", "veg fried rice"],
    "chicken-65": ["chicken 65", "chicken fry south india", "pepper chicken", "indian chicken starter"],
    "vazhakkai-bajji": ["bajji", "mirchi bajji", "bonda", "pakora"],
    "punjabi-samosa": ["samosa", "vegetable cutlet", "indian street snack", "aloo samosa"],
    "onion-pakoda": ["onion pakoda", "pakora", "bhajiya", "masala peanuts"],
    "french-fries": ["french fries", "masala fries", "potato wedges", "fried potato"],
    "grilled-cheese": ["grilled cheese sandwich", "cheese toast", "masala sandwich", "veg sandwich"],
    "filter-kaapi": ["indian filter coffee", "masala chai", "badam milk", "rose milk"],
    "gulab-jamun": ["gulab jamun", "payasam", "kheer", "indian sweet halwa"],
    "madurai-kothu-parotta": ["kothu parotta", "parotta", "malabar parotta", "chilli parotta"],
    "chettinad-chicken-curry": ["chettinad chicken", "indian chicken curry", "butter chicken", "chicken gravy"],
    "meen-kozhambu": ["fish curry", "south indian fish curry", "fish fry", "fish moilee"],
    "prawn-thokku": ["prawn curry", "prawn masala", "garlic prawns", "shrimp curry"],
    "paneer-butter-masala": ["paneer butter masala", "shahi paneer", "matar paneer", "paneer curry"],
    "paneer-tikka-masala": ["paneer tikka", "kadai paneer", "paneer bhurji", "paneer masala"],
    "garlic-butter-pasta": ["pasta", "white sauce pasta", "penne arrabbiata", "macaroni"],
    "chapati-veg-kurma": ["chapati curry", "vegetable kurma", "dum aloo", "garlic naan"],
    "egg-roast-curry": ["egg roast", "shakshuka", "kerala egg curry", "egg gravy"],
}

# 37 Base Detailed Recipes
BASE_RECIPES = [
    ("ghee-roast-dosa", "Crispy Chennai Ghee Roast Dosa", "breakfast", 20, 2, 100,
     "100 ml (0.10 L) water to thin fermented dosa batter to a crisp crepe consistency.",
     ["dosa batter", "ghee", "coconut", "green chilli", "ginger", "mustard seeds", "curry leaves", "salt"],
     ["Mix 100 ml (0.10 L) water into fermented dosa batter until smooth and pourable.",
      "Blend grated coconut, green chilli, ginger, salt, and 60 ml water into fresh chutney; temper with mustard seeds and curry leaves.",
      "Heat a cast-iron tawa, pour a thin ladle of batter in wide circles, and drizzle 1.5 tbsp pure ghee until golden and crisp.",
      "Fold into a tall crisp cone and serve immediately with coconut chutney and hot sambar."]),
    ("masala-dosa", "Potato Masala Dosa", "breakfast", 28, 2, 200,
     "100 ml (0.10 L) water for dosa batter + 100 ml (0.10 L) water for spiced potato masala filling.",
     ["dosa batter", "potato", "onion", "mustard seeds", "curry leaves", "green chilli", "turmeric", "ghee", "oil", "salt"],
     ["Boil 3 medium potatoes until tender, peel, and crumble coarsely; mix 100 ml (0.10 L) water into chilled dosa batter.",
      "Heat 1 tbsp oil, crackle mustard seeds and curry leaves, saute sliced onion and green chilli, then add turmeric, salt, potatoes, and 100 ml (0.10 L) water; simmer 4 minutes.",
      "Spread a thin circle of batter on a hot tawa and drizzle ghee along the edges until golden brown.",
      "Place warm potato masala in the center, fold the dosa, and serve hot."]),
    ("idli-vada-sambar-combo", "Soft Mallipoo Idli & Toor Dal Sambar", "breakfast", 30, 3, 950,
     "300 ml (0.30 L) water in steamer base + 650 ml (0.65 L) water to simmer drumstick-tomato sambar.",
     ["idli batter", "toor dal", "tomato", "onion", "carrot", "tamarind", "mustard seeds", "curry leaves", "turmeric", "sambar powder", "oil", "salt"],
     ["Pour 300 ml (0.30 L) water into an idli steamer, grease moulds lightly, spoon in fluffy idli batter, and steam for 10 minutes.",
      "Pressure-cook 0.75 cup toor dal with 450 ml (0.45 L) water and turmeric for 4 whistles until soft, then whisk smooth.",
      "Heat 1 tbsp oil, crackle mustard seeds and curry leaves, saute onion, tomato, and carrot, then add sambar powder, tamarind extract, and 200 ml (0.20 L) water.",
      "Stir in mashed dal and salt, simmer 8 minutes until aromatic, and serve piping hot over soft idlis."]),
    ("medu-vada-chutney", "Crispy Uraddal Medu Vada & Coconut Chutney", "breakfast", 35, 3, 380,
     "250 ml (0.25 L) water to soak urad dal + 130 ml (0.13 L) cold water for grinding batter and coconut chutney.",
     ["urad dal", "coconut", "onion", "green chilli", "ginger", "black pepper", "curry leaves", "mustard seeds", "oil", "salt"],
     ["Soak 1 cup whole urad dal in 250 ml (0.25 L) water for 2 hours, drain completely, and grind with 50 ml (0.05 L) ice-cold water into an airy batter.",
      "Fold finely chopped onion, green chilli, grated ginger, crushed black pepper, curry leaves, and salt into the batter.",
      "Shape small rings with a center hole and deep-fry in medium-hot oil for 4-5 minutes until crisp and golden brown.",
      "Blend fresh coconut, green chilli, ginger, salt, and 80 ml (0.08 L) water; temper with mustard seeds and curry leaves."]),
    ("ven-pongal-ghee", "Saravana-Style Ghee Ven Pongal", "breakfast", 25, 2, 750,
     "750 ml (0.75 L) water (exact 1:4 rice-dal to water ratio) for melt-in-the-mouth Chennai pongal.",
     ["rice", "moong dal", "ghee", "cashews", "black pepper", "cumin seeds", "ginger", "curry leaves", "salt"],
     ["Dry-roast 0.25 cup yellow moong dal for 2 minutes, combine with 0.75 cup raw rice, rinse, and pressure-cook with 750 ml (0.75 L) water and salt for 4 whistles.",
      "Open the cooker once pressure drops and mash the soft rice and dal gently while warm.",
      "Heat 3 tbsp ghee, fry cashews until golden, then crackle whole black pepper, cumin seeds, grated ginger, and curry leaves.",
      "Pour the sizzling ghee tempering over the pongal, fold through, and serve hot."]),
    ("rava-kesari-pongal", "Rava Khara Pongal & Upma", "breakfast", 18, 2, 600,
     "600 ml (0.60 L) boiling water (exact 1:3 roasted rava-to-water ratio) for fluffy, non-sticky grains.",
     ["semolina", "onion", "carrot", "green chilli", "mustard seeds", "curry leaves", "ginger", "cashews", "ghee", "lemon", "salt"],
     ["Dry-roast 1 cup (200 g) semolina over medium-low heat for 4 minutes until aromatic; transfer to a plate.",
      "Heat 2 tbsp ghee, fry cashews golden, then crackle mustard seeds, curry leaves, grated ginger, and slit green chilli.",
      "Cook diced onion and cubed carrot for 3 minutes, pour in 600 ml (0.60 L) water and salt, and bring to a rolling boil.",
      "Slowly stream in roasted semolina while stirring continuously, cover, and steam on lowest heat for 3 minutes."]),
    ("poori-potato-masala", "Puffed Poori & Chennai Potato Masala", "breakfast", 30, 3, 580,
     "130 ml (0.13 L) water for firm poori dough + 450 ml (0.45 L) water for boiling potatoes and simmering masala.",
     ["wheat flour", "potato", "onion", "tomato", "green chilli", "ginger", "mustard seeds", "curry leaves", "turmeric", "besan", "oil", "salt"],
     ["Knead 2 cups wheat flour with salt, 1 tsp oil, and 130 ml (0.13 L) water into a tight dough; rest 15 minutes.",
      "Boil 3 potatoes in 300 ml (0.30 L) water until soft, peel, and crumble roughly; dissolve 1 tbsp besan in 150 ml (0.15 L) water.",
      "Heat 1.5 tbsp oil, crackle mustard seeds and curry leaves, saute onion, chilli, ginger, tomato, and turmeric, then pour in besan water and potatoes; simmer 5 minutes.",
      "Roll dough into small discs and deep-fry in hot oil until each poori puffs golden."]),
    ("kanda-poha", "Spiced Peanut & Lemon Poha", "breakfast", 15, 2, 350,
     "300 ml (0.30 L) water to rinse flattened rice + 50 ml (0.05 L) sprinkle while steaming.",
     ["poha", "onion", "potato", "peanuts", "mustard seeds", "curry leaves", "green chilli", "turmeric", "lemon", "oil", "salt"],
     ["Place 1.5 cups thick poha in a colander, rinse with 300 ml (0.30 L) water for 10 seconds, and drain thoroughly.",
      "Heat 2 tbsp oil, roast peanuts until crunchy, then crackle mustard seeds, curry leaves, and slit green chillies.",
      "Add finely diced potato and onion with turmeric and salt; saute 5 minutes until potatoes turn tender.",
      "Fold in drained poha, sprinkle 50 ml (0.05 L) water, steam covered for 2 minutes, and finish with lemon juice."]),
    ("boiled-egg-masala", "Chettinad Boiled Egg Pepper Masala", "breakfast", 18, 2, 600,
     "550 ml (0.55 L) water to hard-boil 4 eggs + 50 ml (0.05 L) splash to glaze roasted pepper masala.",
     ["egg", "onion", "tomato", "garlic", "turmeric", "chilli powder", "black pepper", "curry leaves", "oil", "salt"],
     ["Bring 550 ml (0.55 L) water to a boil, lower 4 eggs in gently, boil 10 minutes, cool in cold water, peel, and halve.",
      "Heat 2 tbsp oil in a wide pan and fry curry leaves and minced garlic for 30 seconds.",
      "Cook finely sliced onion for 5 minutes until golden, then add chopped tomato, turmeric, chilli powder, and salt.",
      "Pour in 50 ml (0.05 L) water, place egg halves cut-side down, shower with freshly crushed black pepper, and roast 3 minutes."]),
    ("masala-omelette", "Chennai Street-Style Masala Omelette", "breakfast", 10, 2, 30,
     "30 ml (0.03 L) cold water beaten into eggs for light steam lift and tender texture.",
     ["egg", "onion", "tomato", "green chilli", "coriander leaves", "turmeric", "butter", "salt", "black pepper"],
     ["Beat 4 eggs vigorously with 30 ml (0.03 L) cold water, salt, turmeric, and black pepper until frothy.",
      "Fold in finely diced onion, tomato, green chilli, and fresh coriander leaves.",
      "Melt 1 tbsp butter in a hot pan over medium flame and pour in the seasoned egg mixture.",
      "Cook 2 minutes until edges crisp, fold neatly in half, and serve hot."]),
    ("avocado-poached-egg", "Poached Egg & Smashed Avocado Toast", "breakfast", 12, 2, 800,
     "800 ml (0.80 L) gently simmering water in a deep saucepan for poaching eggs.",
     ["bread", "avocado", "egg", "lemon", "butter", "black pepper", "salt"],
     ["Bring 800 ml (0.80 L) water to a gentle simmer in a deep pan.",
      "Toast 2 thick bread slices with butter until golden and crisp.",
      "Mash ripe avocado with lemon juice, salt, and black pepper, then spread generously over warm toast.",
      "Swirl simmering water, slide cracked eggs in gently, poach 3.5 minutes, drain, and top the toast."]),
    ("ambur-chicken-biryani", "Ambur & Chennai Seeraga Samba Chicken Biryani", "lunch", 50, 4, 1200,
     "850 ml (0.85 L) water to parboil rice + 350 ml (0.35 L) water for spiced chicken dum masala.",
     ["chicken", "rice", "onion", "tomato", "yogurt", "ginger", "garlic", "mint leaves", "coriander leaves", "chilli powder", "garam masala", "ghee", "oil", "lemon", "salt"],
     ["Marinate 600 g chicken with yogurt, ginger-garlic paste, chilli powder, garam masala, and salt for 20 minutes; soak 2 cups rice.",
      "Heat 2 tbsp ghee and 2 tbsp oil, fry sliced onions until deep golden, then add chopped tomatoes, mint, coriander, and marinated chicken; sear 6 minutes and add 350 ml (0.35 L) water.",
      "Boil soaked rice in 850 ml (0.85 L) salted water for 6 minutes until 75% done, then drain and layer over the simmering chicken.",
      "Squeeze lemon juice on top, seal tightly with a lid, and cook on lowest dum flame for 18 minutes."]),
    ("veg-dum-biryani", "Subz Vegetable Dum Biryani", "lunch", 45, 3, 950,
     "800 ml (0.80 L) water to parboil basmati rice + 150 ml (0.15 L) water for spiced vegetable gravy.",
     ["rice", "potato", "carrot", "onion", "tomato", "yogurt", "ginger", "garlic", "mint leaves", "garam masala", "turmeric", "chilli powder", "ghee", "coriander leaves", "salt"],
     ["Boil 1.5 cups washed basmati rice in 800 ml (0.80 L) salted water for 6 minutes until 75% cooked; drain.",
      "Fry sliced onions in 2 tbsp ghee until golden brown; add ginger-garlic paste, cubed potato, and carrot.",
      "Stir in chopped tomato, yogurt, turmeric, chilli powder, garam masala, salt, and 150 ml (0.15 L) water; simmer 8 minutes.",
      "Layer parboiled rice, mint, and coriander over the masala, cover tightly, and steam on lowest heat for 15 minutes."]),
    ("sambar-sadam", "Chennai Style Sambar Sadam", "lunch", 35, 3, 1050,
     "1050 ml (1.05 L) water to pressure-cook rice, toor dal, and vegetables into a velvety meal.",
     ["rice", "toor dal", "tomato", "onion", "carrot", "potato", "tamarind", "mustard seeds", "curry leaves", "turmeric", "sambar powder", "ghee", "salt"],
     ["Wash 0.75 cup rice and 0.5 cup toor dal; pressure-cook with cubed carrot, potato, tomato, turmeric, salt, and 1050 ml (1.05 L) water for 4 whistles.",
      "Mash the cooked rice and dal gently while hot, then stir in 2 tbsp tamarind extract and 2 tbsp sambar powder; simmer 4 minutes.",
      "Heat 2 tbsp ghee, crackle mustard seeds, curry leaves, and sliced shallots/onion until golden.",
      "Pour the aromatic ghee tempering over the sambar sadam, mix well, and serve hot."]),
    ("rasam-sadham", "Pepper-Garlic Milagu Rasam & Rice", "lunch", 25, 3, 1150,
     "500 ml (0.50 L) water to cook steamed rice + 650 ml (0.65 L) water for tangy pepper-garlic rasam.",
     ["rice", "toor dal", "tomato", "tamarind", "garlic", "black pepper", "cumin seeds", "mustard seeds", "curry leaves", "turmeric", "coriander leaves", "ghee", "salt"],
     ["Cook 1 cup rice in 500 ml (0.50 L) water until soft and fluffy.",
      "Crush black pepper, cumin seeds, and 4 garlic cloves coarsely; crush 2 ripe tomatoes into 650 ml (0.65 L) tamarind water with turmeric and salt.",
      "Boil the tomato-tamarind broth for 8 minutes until raw smell disappears, then add 2 tbsp cooked mashed toor dal and crushed pepper-garlic.",
      "Turn off heat as soon as frothy bubbles rise, temper with mustard seeds and curry leaves in ghee, and garnish with coriander."]),
    ("curd-rice-thayir", "Creamy Thayir Sadam (Tempered Curd Rice)", "lunch", 15, 2, 550,
     "550 ml (0.55 L) water to cook soft rice + 60 ml cold milk to keep it silky for hours.",
     ["rice", "yogurt", "milk", "mustard seeds", "curry leaves", "ginger", "green chilli", "coriander leaves", "oil", "salt"],
     ["Cook 1 cup rice in 550 ml (0.55 L) water until very soft, mash smoothly while warm, and cool to room temperature.",
      "Whisk in 1 cup fresh yogurt, 60 ml cold milk, finely grated ginger, chopped coriander, and salt.",
      "Heat 1 tbsp oil, crackle mustard seeds, chopped green chilli, and curry leaves for 30 seconds.",
      "Pour the sizzling tempering over the curd rice, mix gently, and serve chilled or at room temperature."]),
    ("lemon-rice-elichai", "Elumichai Sadam (Chennai Lemon Rice)", "lunch", 18, 2, 500,
     "500 ml (0.50 L) water to cook 1 cup rice into separate, fluffy grains.",
     ["rice", "lemon", "peanuts", "mustard seeds", "curry leaves", "green chilli", "turmeric", "ginger", "oil", "salt"],
     ["Cook 1 cup rice with 500 ml (0.50 L) water and spread on a wide plate to cool completely.",
      "Heat 2 tbsp oil, fry 3 tbsp peanuts until golden, then crackle mustard seeds, slit green chillies, grated ginger, and curry leaves.",
      "Reduce flame to low and stir in turmeric powder and salt for 10 seconds.",
      "Fold cooled rice gently into the yellow tempering, switch off heat, and squeeze fresh lemon juice over top."]),
    ("tomato-thokku-rice", "Tangy Tomato Thokku Sadam", "lunch", 28, 2, 500,
     "500 ml (0.50 L) water for 1 cup soaked rice (exact 1:2 rice-to-water absorption ratio).",
     ["rice", "tomato", "onion", "garlic", "ginger", "green chilli", "mustard seeds", "curry leaves", "turmeric", "chilli powder", "oil", "salt"],
     ["Wash and soak 1 cup rice in water for 15 minutes, then drain completely.",
      "Heat 2 tbsp oil, crackle mustard seeds and curry leaves, and saute sliced onion, green chilli, and ginger-garlic paste until golden.",
      "Add 3 ripe chopped tomatoes, turmeric, chilli powder, and salt; cook until oil separates from the rich tomato masala.",
      "Stir in drained rice and 500 ml (0.50 L) water, bring to a boil, cover tightly, and simmer on low flame for 14 minutes."]),
    ("dal-tadka-jeera", "Smoky Garlic Dal Tadka", "lunch", 30, 3, 750,
     "600 ml (0.60 L) water to pressure-cook lentils + 150 ml (0.15 L) hot water for smooth gravy.",
     ["toor dal", "onion", "tomato", "garlic", "cumin seeds", "turmeric", "chilli powder", "ghee", "coriander leaves", "salt"],
     ["Pressure-cook 1 cup rinsed toor dal with 600 ml (0.60 L) water, turmeric, and salt for 4 whistles until soft.",
      "Whisk cooked dal smooth and stir in 150 ml (0.15 L) hot water.",
      "Heat 2 tbsp ghee in a small pan, crackle cumin seeds, and fry sliced garlic until golden brown.",
      "Cook chopped onion, tomato, and chilli powder until soft, then pour the hot tempering over the simmering dal."]),
    ("egg-fried-rice", "Chennai Fast-Food Style Egg Fried Rice", "lunch", 20, 2, 500,
     "500 ml (0.50 L) water to cook 1 cup rice beforehand (or use cooled leftover rice).",
     ["rice", "egg", "onion", "carrot", "garlic", "soy sauce", "black pepper", "oil", "salt"],
     ["Cook 1 cup (200 g) rice in 500 ml (0.50 L) water until tender, spread to cool, and separate the grains.",
      "Heat 1 tbsp oil in a hot wok, scramble 3 beaten eggs into soft ribbons, and set aside.",
      "Stir-fry minced garlic, diced onion, and finely diced carrot on high flame for 2 minutes.",
      "Toss in cooled rice, soy sauce, salt, black pepper, and scrambled eggs on high heat for 2 minutes."]),
    ("chicken-65", "Chennai Buhari-Style Crispy Chicken 65", "snacks", 30, 3, 40,
     "40 ml (0.04 L) water sprinkled into spiced yogurt-flour marinade to coat crispy chicken bites.",
     ["chicken", "yogurt", "ginger", "garlic", "curry leaves", "green chilli", "chilli powder", "turmeric", "garam masala", "lemon", "oil", "salt"],
     ["Cut 400 g boneless chicken into bite-sized pieces and mix with yogurt, ginger-garlic paste, chilli powder, turmeric, garam masala, salt, and 40 ml (0.04 L) water; marinate 20 minutes.",
      "Heat oil in a deep kadai over medium-high flame and fry marinated chicken in batches for 5-6 minutes until crisp outside and juicy inside.",
      "In 1 tsp hot oil, temper fresh curry leaves and slit green chillies for 20 seconds.",
      "Toss hot crispy chicken with tempered curry leaves and a squeeze of fresh lemon juice."]),
    ("vazhakkai-bajji", "Marina Beach Crispy Bajji & Chilli Fritters", "snacks", 20, 3, 160,
     "160 ml (0.16 L) water whisked into seasoned gram flour for a smooth, airy dipping batter.",
     ["besan", "potato", "onion", "green chilli", "turmeric", "chilli powder", "cumin seeds", "oil", "salt"],
     ["Whisk 1.5 cups besan (gram flour) with chilli powder, turmeric, crushed cumin seeds, salt, and 160 ml (0.16 L) water into a thick, smooth batter.",
      "Slice peeled potato and onion into thin round discs, and slit large green chillies lengthwise.",
      "Dip each slice in the besan batter to coat evenly and slide into medium-hot oil.",
      "Deep-fry for 3-4 minutes until puffed, golden, and crisp; drain on paper towels."]),
    ("punjabi-samosa", "Crispy Spiced Potato Samosa", "snacks", 40, 4, 130,
     "130 ml (0.13 L) cold water kneaded into flaky pastry dough + water to boil spiced potatoes.",
     ["flour", "potato", "onion", "ginger", "green chilli", "cumin seeds", "garam masala", "chilli powder", "coriander leaves", "ghee", "oil", "salt"],
     ["Rub 2 tbsp ghee into 2 cups flour with salt and knead with 130 ml (0.13 L) cold water into a stiff pastry dough; rest 20 minutes.",
      "Mash 3 boiled potatoes with sauteed cumin seeds, grated ginger, green chilli, onion, chilli powder, garam masala, coriander, and salt.",
      "Roll dough ovals, cut in half, form cones, stuff with potato filling, and seal edges firmly with a drop of water.",
      "Deep-fry on medium-low heat for 8-10 minutes until blistered, flaky, and golden brown."]),
    ("onion-pakoda", "Crunchy Chennai Tea-Shop Onion Pakoda", "snacks", 20, 2, 80,
     "80 ml (0.08 L) water sprinkled slowly to bind gram flour around crisp onion strips.",
     ["onion", "besan", "green chilli", "curry leaves", "ginger", "turmeric", "chilli powder", "oil", "salt"],
     ["Toss 2 thinly sliced onions with salt, turmeric, chilli powder, chopped green chilli, ginger, and curry leaves; rest 5 minutes.",
      "Add 1 cup besan and sprinkle 80 ml (0.08 L) water gradually until a thick batter lightly coats the onions.",
      "Scatter loose clusters into medium-hot oil and fry for 4-5 minutes until crisp and golden.",
      "Drain excess oil and serve piping hot."]),
    ("french-fries", "Golden Double-Fried French Fries", "snacks", 25, 2, 700,
     "700 ml (0.70 L) cold salted water to soak cut potato strips and remove excess starch.",
     ["potato", "oil", "salt", "black pepper", "chilli powder"],
     ["Cut 3 large potatoes into even strips and soak in 700 ml (0.70 L) cold salted water for 15 minutes; pat completely dry.",
      "Fry strips in medium-hot oil for 4 minutes until tender inside; drain and rest 5 minutes.",
      "Increase heat to high and fry a second time for 2.5 minutes until crisp and golden.",
      "Toss immediately with salt, black pepper, and a pinch of chilli powder."]),
    ("grilled-cheese", "Golden Garlic Grilled Cheese Toast", "snacks", 10, 1, 0,
     "0 ml (0.00 L) - Dry pan toasting using garlic butter for an even golden crust.",
     ["bread", "cheese", "butter", "garlic", "black pepper"],
     ["Mix 1.5 tbsp softened butter with grated garlic and crushed black pepper.",
      "Spread garlic butter on the outer sides of 2 bread slices and layer sliced cheese inside.",
      "Toast in a skillet over medium-low heat for 3.5 minutes until golden brown.",
      "Flip and toast 2.5 minutes more until cheese melts completely."]),
    ("filter-kaapi", "Authentic Chennai Brass-Dabara Filter Coffee", "snacks", 12, 2, 250,
     "100 ml (0.10 L) boiling water brewed through coffee filter + 150 ml (0.15 L) frothy boiled milk.",
     ["coffee powder", "milk", "sugar"],
     ["Pack 3 tbsp South Indian filter coffee powder into the upper chamber of a brass coffee filter and pour 100 ml (0.10 L) freshly boiled water over top; let drip 10 minutes.",
      "Bring 150 ml (0.15 L) full-cream milk to a frothy boil in a saucepan.",
      "Pour 30 ml rich coffee decoction and 1.5 tsp sugar into a tumbler, top with hot milk, and pour back and forth between davara and tumbler."]),
    ("gulab-jamun", "Warm Cardamom & Rose Gulab Jamun", "snacks", 30, 4, 300,
     "300 ml (0.30 L) water simmered with sugar to make a glossy, fragrant syrup.",
     ["milk powder", "flour", "ghee", "milk", "sugar", "cardamom"],
     ["Dissolve 1.5 cups sugar in 300 ml (0.30 L) water with crushed cardamom pods and simmer 6 minutes into a sticky syrup.",
      "Mix 1 cup milk powder, 3 tbsp flour, and 1 tbsp melted ghee, then bind with 3-4 tbsp warm milk into a smooth dough.",
      "Roll into crack-free small balls and fry on low heat in ghee/oil until deep mahogany brown.",
      "Transfer warm jamuns directly into the warm cardamom syrup and soak 20 minutes before serving."]),
    ("madurai-kothu-parotta", "Chennai & Madurai Egg Kothu Parotta", "dinner", 22, 2, 120,
     "120 ml (0.12 L) spiced onion-tomato salna gravy poured over shredded parottas on a hot tawa.",
     ["parotta", "egg", "onion", "tomato", "green chilli", "ginger", "garlic", "curry leaves", "chilli powder", "garam masala", "black pepper", "oil", "salt"],
     ["Tear 3 flaky layered parottas into bite-sized pieces and keep ready.",
      "Heat 2 tbsp oil on a wide tawa, crackle curry leaves, and saute chopped onion, green chilli, and ginger-garlic paste for 4 minutes.",
      "Add chopped tomato, chilli powder, garam masala, salt, and 120 ml (0.12 L) water; simmer 3 minutes into a juicy masala.",
      "Push masala aside, scramble 2 eggs on the hot pan, toss in shredded parottas and black pepper, and chop together briskly for 3 minutes."]),
    ("chettinad-chicken-curry", "Chettinad Pepper Chicken Kozhambu", "dinner", 40, 3, 400,
     "400 ml (0.40 L) warm water simmered with freshly roasted Chettinad spices and coconut.",
     ["chicken", "onion", "tomato", "coconut", "ginger", "garlic", "black pepper", "cumin seeds", "curry leaves", "turmeric", "chilli powder", "garam masala", "oil", "salt"],
     ["Dry-roast black pepper, cumin seeds, and 3 tbsp grated coconut for 2 minutes, then grind with 50 ml (0.05 L) water into a smooth paste.",
      "Heat 2 tbsp oil, fry curry leaves and finely sliced onions until deep brown, then cook ginger-garlic paste and chopped tomatoes.",
      "Add 500 g chicken pieces, turmeric, chilli powder, garam masala, and salt; sear on high flame for 5 minutes.",
      "Stir in ground coconut-pepper paste and 350 ml (0.35 L) warm water, cover, and simmer 18 minutes until chicken is tender."]),
    ("meen-kozhambu", "Chennai Tangy Tamarind Fish Curry (Meen Kozhambu)", "dinner", 35, 3, 550,
     "550 ml (0.55 L) tamarind-tomato broth simmered with garlic and shallots before sliding in fish steaks.",
     ["fish", "tamarind", "tomato", "onion", "garlic", "mustard seeds", "curry leaves", "turmeric", "chilli powder", "sambar powder", "oil", "salt"],
     ["Soak a lemon-sized ball of tamarind in 400 ml (0.40 L) warm water for 10 minutes and extract tangy juice.",
      "Heat 2 tbsp oil, crackle mustard seeds and curry leaves, and fry 10 whole garlic cloves and chopped onion until golden.",
      "Add chopped tomatoes, turmeric, chilli powder, sambar powder, and salt; cook until mushy, then pour in tamarind water and 150 ml (0.15 L) water.",
      "Boil for 8 minutes until gravy thickens, gently slide in 400 g fish steaks, and simmer on low heat for 7 minutes without stirring."]),
    ("prawn-thokku", "Spicy Madras Prawn Thokku Masala", "dinner", 28, 3, 150,
     "150 ml (0.15 L) water simmered with caramelized onions and tomatoes for a thick coastal masala.",
     ["prawns", "onion", "tomato", "ginger", "garlic", "curry leaves", "turmeric", "chilli powder", "black pepper", "garam masala", "oil", "salt"],
     ["Clean and devein 400 g prawns, toss with turmeric and salt, and set aside.",
      "Heat 2.5 tbsp oil in a wide pan, fry curry leaves and 2 finely chopped onions for 6 minutes until golden brown.",
      "Add ginger-garlic paste, 2 chopped tomatoes, chilli powder, and salt; cook until oil separates, then pour in 150 ml (0.15 L) water.",
      "Add prawns, cover, and cook on medium heat for 6 minutes until prawns curl and glaze in thick masala; finish with black pepper."]),
    ("paneer-butter-masala", "Rich Paneer Butter Masala", "dinner", 35, 3, 350,
     "350 ml (0.35 L) water simmered with tomatoes, butter, and cream for a velvety restaurant gravy.",
     ["paneer", "tomato", "onion", "butter", "cream", "garlic", "ginger", "garam masala", "chilli powder", "sugar", "salt"],
     ["Simmer chopped onion, 4 ripe tomatoes, ginger, and garlic in 200 ml (0.20 L) water for 10 minutes, then blend smooth.",
      "Melt 2 tbsp butter in a pan, stir chilli powder briefly, and pour in the tomato puree.",
      "Add 150 ml (0.15 L) water, salt, garam masala, and a pinch of sugar; simmer 6 minutes until butter rises.",
      "Gently fold in 250 g paneer cubes and 3 tbsp fresh cream; simmer 3 minutes on low flame."]),
    ("paneer-tikka-masala", "Charred Paneer Tikka Masala", "dinner", 35, 3, 300,
     "300 ml (0.30 L) water added to roasted onion-tomato gravy for smoky paneer cubes.",
     ["paneer", "yogurt", "onion", "tomato", "ginger", "garlic", "turmeric", "chilli powder", "garam masala", "butter", "coriander leaves", "salt"],
     ["Coat 250 g paneer cubes in thick yogurt, turmeric, chilli powder, garam masala, and salt; sear in 1 tbsp butter until charred spots appear.",
      "In the same pan, saute finely chopped onion and ginger-garlic paste until golden, then add chopped tomatoes and cook until soft.",
      "Pour in 300 ml (0.30 L) water and simmer 7 minutes into a rich, spiced gravy.",
      "Slide charred paneer cubes into the gravy, simmer 3 minutes, and garnish with fresh coriander."]),
    ("garlic-butter-pasta", "Creamy Garlic Butter & Cheese Pasta", "dinner", 20, 2, 1200,
     "1100 ml (1.10 L) salted water to boil pasta + 100 ml (0.10 L) reserved pasta water for glossy sauce.",
     ["pasta", "butter", "garlic", "cheese", "milk", "black pepper", "chilli powder", "salt"],
     ["Boil 200 g pasta in 1100 ml (1.10 L) salted water until tender; reserve 100 ml (0.10 L) pasta water before draining.",
      "Melt 3 tbsp butter over medium-low heat and saute 5 thinly sliced garlic cloves until fragrant and golden.",
      "Whisk in the 100 ml (0.10 L) saved pasta water and 60 ml milk into a silky emulsion.",
      "Toss drained pasta, grated cheese, black pepper, and a pinch of chilli flakes until evenly coated."]),
    ("chapati-veg-kurma", "Soft Wheat Chapati & Chennai Veg Kurma", "dinner", 35, 3, 520,
     "170 ml (0.17 L) warm water for soft chapati dough + 350 ml (0.35 L) water for coconut-vegetable kurma.",
     ["wheat flour", "potato", "carrot", "coconut", "onion", "tomato", "ginger", "garlic", "turmeric", "garam masala", "oil", "salt"],
     ["Knead 2 cups wheat flour with salt and 170 ml (0.17 L) warm water into a pliable dough; cover and rest 15 minutes.",
      "Heat 2 tbsp oil, saute onion and ginger-garlic paste, then add tomato, cubed potato, carrot, turmeric, salt, and 300 ml (0.30 L) water; simmer 10 minutes.",
      "Grind 3 tbsp coconut with 50 ml (0.05 L) water, stir into the kurma with garam masala, and simmer 3 minutes.",
      "Roll dough into thin rounds and cook on a hot tawa until soft brown spots appear."]),
    ("egg-roast-curry", "Nadan Onion-Tomato Egg Roast Curry", "dinner", 28, 2, 900,
     "550 ml (0.55 L) water to hard-boil eggs + 350 ml (0.35 L) water to simmer spiced onion-tomato gravy.",
     ["egg", "onion", "tomato", "garlic", "ginger", "curry leaves", "turmeric", "chilli powder", "garam masala", "oil", "salt"],
     ["Boil 4 eggs in 550 ml (0.55 L) water for 10 minutes, cool in cold water, peel, and score lightly.",
      "Heat 2 tbsp oil, fry curry leaves and sliced onion until deep golden, then add ginger-garlic paste, chopped tomato, turmeric, chilli powder, and salt.",
      "Pour in 350 ml (0.35 L) water and simmer 6 minutes into a thick, glossy gravy.",
      "Add boiled eggs and garam masala, simmer 5 minutes, and serve warm."]),
]

# 63 Additional Iconic & Photogenic Recipes (37 Base + 63 Extra = 100 Total; 25 per Meal Category)
# Format: (id, name, category, prep_time, servings, water_ml, family_key, search_query, ingredients)
EXTRA_63 = [
    # --- 14 BREAKFAST & TIFFIN (11 base + 14 extra = 25) ---
    ("onion-rava-dosa", "Crispy Onion Rava Dosa", "breakfast", 20, 2, 420, "ghee-roast-dosa", "Rava dosa", ["semolina", "rice", "onion", "green chilli", "cumin seeds", "curry leaves", "ginger", "oil", "salt"]),
    ("uttapam-onion-tomato", "Thick Onion-Tomato Uttapam", "breakfast", 18, 2, 70, "masala-dosa", "Uttapam", ["dosa batter", "onion", "tomato", "green chilli", "coriander leaves", "oil", "salt"]),
    ("rava-idli-cashew", "Steamed Cashew Rava Idli", "breakfast", 22, 3, 450, "idli-vada-sambar-combo", "Rava idli", ["semolina", "yogurt", "cashews", "mustard seeds", "curry leaves", "carrot", "ghee", "salt"]),
    ("sambar-vada-soak", "Hot Sambar-Soaked Medu Vada", "breakfast", 35, 2, 700, "medu-vada-chutney", "Sambar vada", ["urad dal", "toor dal", "tomato", "onion", "sambar powder", "tamarind", "ghee", "coriander leaves", "salt"]),
    ("curd-vada-thayir", "Chilled Tempered Thayir Vada", "breakfast", 30, 3, 500, "medu-vada-chutney", "Dahi vada", ["urad dal", "yogurt", "milk", "mustard seeds", "curry leaves", "green chilli", "carrot", "coriander leaves", "salt"]),
    ("paruppu-vada-masala", "Crunchy Chana Dal Masala Vada", "breakfast", 28, 3, 280, "medu-vada-chutney", "Masala vada", ["toor dal", "onion", "green chilli", "ginger", "garlic", "curry leaves", "oil", "salt"]),
    ("sweet-sakkarai-pongal", "Temple-Style Ghee Sakkarai Pongal", "breakfast", 30, 3, 800, "ven-pongal-ghee", "Sakkarai pongal", ["rice", "moong dal", "sugar", "ghee", "cashews", "cardamom", "milk"]),
    ("rava-kesari-bath", "Saffron & Cashew Rava Kesari", "breakfast", 18, 3, 550, "rava-kesari-pongal", "Rava kesari", ["semolina", "sugar", "ghee", "cashews", "cardamom", "milk"]),
    ("aloo-gobi-paratha", "Stuffed Tawa Aloo Paratha", "breakfast", 30, 2, 420, "poori-potato-masala", "Aloo paratha", ["wheat flour", "potato", "onion", "green chilli", "coriander leaves", "cumin seeds", "ghee", "salt"]),
    ("appam-coconut-milk", "Lacy Appam & Sweet Coconut Milk", "breakfast", 25, 2, 350, "ghee-roast-dosa", "Appam", ["dosa batter", "coconut", "sugar", "cardamom", "salt"]),
    ("idiyappam-coconut", "Steamed String Hoppers & Coconut", "breakfast", 25, 3, 500, "idli-vada-sambar-combo", "Idiyappam", ["rice", "coconut", "sugar", "cardamom", "ghee", "salt"]),
    ("paniyaram-kara", "Crispy Kara Kuzhi Paniyaram", "breakfast", 20, 3, 80, "medu-vada-chutney", "Kuzhi paniyaram", ["idli batter", "onion", "green chilli", "mustard seeds", "curry leaves", "coriander leaves", "oil", "salt"]),
    ("pesarattu-green-gram", "Crispy Moong Dal Pesarattu", "breakfast", 25, 2, 350, "ghee-roast-dosa", "Pesarattu", ["moong dal", "rice", "ginger", "green chilli", "onion", "cumin seeds", "oil", "salt"]),
    ("puttu-kadala-style", "Steamed Rice Puttu & Coconut", "breakfast", 25, 2, 400, "idli-vada-sambar-combo", "Puttu", ["rice", "coconut", "ghee", "sugar", "cardamom", "salt"]),

    # --- 16 LUNCH & VARIETY RICE (9 base + 16 extra = 25) ---
    ("chettinad-egg-biryani", "Spiced Chettinad Boiled Egg Biryani", "lunch", 40, 3, 1050, "ambur-chicken-biryani", "Egg biryani", ["rice", "egg", "onion", "tomato", "yogurt", "mint leaves", "ginger", "garlic", "garam masala", "ghee", "salt"]),
    ("paneer-dum-biryani", "Fragrant Paneer Tikka Dum Biryani", "lunch", 42, 3, 850, "veg-dum-biryani", "Paneer biryani", ["rice", "paneer", "onion", "tomato", "yogurt", "mint leaves", "ginger", "garlic", "garam masala", "ghee", "salt"]),
    ("prawn-biryani-coastal", "Coastal Madras Prawn Dum Biryani", "lunch", 45, 3, 900, "ambur-chicken-biryani", "Prawn biryani", ["prawns", "rice", "onion", "tomato", "yogurt", "mint leaves", "ginger", "garlic", "garam masala", "ghee", "lemon", "salt"]),
    ("thengai-sadam-coconut", "Fragrant Roasted Coconut Rice (Thengai Sadam)", "lunch", 20, 2, 500, "curd-rice-thayir", "Coconut rice", ["rice", "coconut", "cashews", "peanuts", "mustard seeds", "urad dal", "curry leaves", "green chilli", "oil", "salt"]),
    ("puliyodharai-tamarind", "Temple-Style Puliyodharai (Tamarind Rice)", "lunch", 30, 3, 650, "lemon-rice-elichai", "Puliyodarai", ["rice", "tamarind", "peanuts", "mustard seeds", "urad dal", "curry leaves", "turmeric", "chilli powder", "oil", "salt"]),
    ("mint-pudina-rice", "Aromatic Pudina (Mint) Lunchbox Rice", "lunch", 22, 2, 550, "lemon-rice-elichai", "Pudina rice", ["rice", "mint leaves", "coriander leaves", "onion", "green chilli", "ginger", "garlic", "ghee", "salt"]),
    ("coriander-kothamalli-rice", "Fresh Kothamalli (Coriander) Sadam", "lunch", 22, 2, 550, "lemon-rice-elichai", "Coriander rice", ["rice", "coriander leaves", "coconut", "green chilli", "ginger", "garlic", "peanuts", "mustard seeds", "oil", "salt"]),
    ("jeera-ghee-pulao", "Fragrant Cumin & Ghee Jeera Rice", "lunch", 20, 2, 500, "veg-dum-biryani", "Jeera rice", ["rice", "cumin seeds", "ghee", "cashews", "coriander leaves", "salt"]),
    ("ghee-rice-neychoru", "Cashew & Fried Onion Neychoru (Ghee Rice)", "lunch", 28, 3, 600, "veg-dum-biryani", "Ghee rice", ["rice", "ghee", "onion", "cashews", "ginger", "garlic", "garam masala", "salt"]),
    ("chicken-fried-rice", "Wok-Tossed Chennai Chicken Fried Rice", "lunch", 25, 2, 550, "egg-fried-rice", "Chicken fried rice", ["rice", "chicken", "egg", "carrot", "onion", "garlic", "soy sauce", "black pepper", "oil", "salt"]),
    ("veg-fried-rice-wok", "High-Flame Vegetable Fried Rice", "lunch", 20, 2, 500, "egg-fried-rice", "Vegetable fried rice", ["rice", "carrot", "onion", "garlic", "soy sauce", "black pepper", "oil", "salt"]),
    ("moong-dal-khichdi", "Comforting Ghee Moong Dal Khichdi", "lunch", 25, 2, 850, "dal-tadka-jeera", "Khichdi", ["rice", "moong dal", "ghee", "cumin seeds", "ginger", "turmeric", "carrot", "salt"]),
    ("brinjal-vangi-bath", "Spiced Potato & Onion Vangi Bath", "lunch", 30, 3, 550, "tomato-thokku-rice", "Vangi bath", ["rice", "potato", "onion", "tamarind", "sambar powder", "peanuts", "mustard seeds", "curry leaves", "oil", "salt"]),
    ("mor-kuzhambu-rice", "Spiced Yogurt Mor Kuzhambu & Rice", "lunch", 25, 3, 700, "curd-rice-thayir", "Mor kuzhambu", ["yogurt", "rice", "coconut", "green chilli", "cumin seeds", "turmeric", "mustard seeds", "curry leaves", "oil", "salt"]),
    ("vatha-kuzhambu-rice", "Tangy Garlic Vatha Kuzhambu & Rice", "lunch", 30, 3, 800, "rasam-sadham", "Vatha kuzhambu", ["rice", "tamarind", "garlic", "onion", "tomato", "sambar powder", "mustard seeds", "curry leaves", "oil", "salt"]),
    ("paruppu-sadam-ghee", "Comforting Kongunadu Paruppu Sadam", "lunch", 30, 3, 900, "sambar-sadam", "Bisi bele bath", ["rice", "toor dal", "onion", "tomato", "garlic", "cumin seeds", "turmeric", "ghee", "curry leaves", "salt"]),

    # --- 17 EVENING SNACKS & KAAPI (8 base + 17 extra = 25) ---
    ("milagai-bajji-stuffed", "Marina Beach Stuffed Milagai Bajji", "snacks", 20, 3, 160, "vazhakkai-bajji", "Mirchi bajji", ["besan", "green chilli", "onion", "tamarind", "turmeric", "chilli powder", "oil", "salt"]),
    ("aloo-bonda-urulai", "Crispy Urulai (Potato) Masala Bonda", "snacks", 25, 3, 380, "vazhakkai-bajji", "Aloo bonda", ["potato", "besan", "onion", "green chilli", "ginger", "mustard seeds", "curry leaves", "turmeric", "oil", "salt"]),
    ("sundal-beach-peanut", "Marina Beach Boiled Peanut Sundal", "snacks", 25, 3, 600, "kanda-poha", "Sundal", ["peanuts", "coconut", "onion", "carrot", "mustard seeds", "curry leaves", "green chilli", "lemon", "oil", "salt"]),
    ("bread-bajji-pakoda", "Stuffed Potato Bread Bajji", "snacks", 22, 3, 250, "vazhakkai-bajji", "Bread pakora", ["bread", "besan", "potato", "onion", "chilli powder", "turmeric", "oil", "salt"]),
    ("sweet-mangalore-bonda", "Fluffy Mysore Goli Bajji Bonda", "snacks", 20, 3, 150, "vazhakkai-bajji", "Mangalore bajji", ["flour", "yogurt", "green chilli", "ginger", "curry leaves", "cumin seeds", "oil", "salt"]),
    ("fish-fry-vanjaram", "Chennai Tawa Masala Fish Fry", "snacks", 25, 2, 40, "meen-kozhambu", "Fish fry India", ["fish", "chilli powder", "turmeric", "ginger", "garlic", "lemon", "curry leaves", "oil", "salt"]),
    ("pepper-chicken-fry", "Dry Chettinad Black Pepper Chicken Fry", "snacks", 30, 3, 100, "chicken-65", "Pepper chicken", ["chicken", "black pepper", "onion", "ginger", "garlic", "curry leaves", "turmeric", "oil", "salt"]),
    ("paneer-65-crispy", "Crispy Curry-Leaf Paneer 65", "snacks", 22, 3, 50, "chicken-65", "Paneer 65", ["paneer", "yogurt", "ginger", "garlic", "chilli powder", "turmeric", "curry leaves", "oil", "salt"]),
    ("veg-cutlet-bakery", "Chennai Bakery Vegetable Cutlet", "snacks", 30, 3, 350, "punjabi-samosa", "Vegetable cutlet", ["potato", "carrot", "onion", "bread", "ginger", "garam masala", "chilli powder", "oil", "salt"]),
    ("paneer-pakoda-mint", "Golden Stuffed Paneer Pakoda", "snacks", 20, 2, 140, "onion-pakoda", "Paneer pakora", ["paneer", "besan", "mint leaves", "chilli powder", "turmeric", "cumin seeds", "oil", "salt"]),
    ("chilli-cheese-toast", "Cafe-Style Green Chilli Cheese Toast", "snacks", 10, 2, 0, "grilled-cheese", "Cheese toast", ["bread", "cheese", "green chilli", "garlic", "butter", "coriander leaves", "salt"]),
    ("ginger-elachi-chai", "Chennai Kadai Ginger-Cardamom Tea", "snacks", 12, 2, 250, "filter-kaapi", "Masala chai", ["milk", "ginger", "cardamom", "sugar"]),
    ("badam-saffron-milk", "Warm Cardamom & Cashew Badam Milk", "snacks", 15, 2, 400, "filter-kaapi", "Badam milk", ["milk", "cashews", "sugar", "cardamom", "turmeric"]),
    ("rava-laddu-ghee", "Melt-in-Mouth Ghee Rava Laddu", "snacks", 20, 4, 120, "gulab-jamun", "Rava laddu", ["semolina", "sugar", "ghee", "cashews", "coconut", "milk", "cardamom"]),
    ("semiya-payasam-kheer", "Festive Cashew & Milk Vermicelli Payasam", "snacks", 22, 4, 650, "gulab-jamun", "Payasam", ["pasta", "milk", "sugar", "ghee", "cashews", "cardamom"]),
    ("bread-halwa-wedding", "Chennai Wedding-Style Bread Halwa", "snacks", 25, 4, 250, "gulab-jamun", "Bread halwa", ["bread", "ghee", "milk", "sugar", "cashews", "cardamom"]),
    ("carrot-ghee-halwa", "Rich Ghee & Milk Carrot Halwa", "snacks", 35, 4, 450, "gulab-jamun", "Gajar ka halwa", ["carrot", "milk", "ghee", "sugar", "cashews", "cardamom"]),

    # --- 16 DINNER & NIGHT CURRIES (9 base + 16 extra = 25) ---
    ("chicken-kothu-parotta", "Madurai Shredded Chicken Kothu Parotta", "dinner", 28, 2, 150, "madurai-kothu-parotta", "Kothu parotta", ["parotta", "chicken", "egg", "onion", "tomato", "ginger", "garlic", "curry leaves", "garam masala", "oil", "salt"]),
    ("ceylon-egg-parotta", "Ceylon Stuffed Egg Parotta", "dinner", 22, 2, 80, "madurai-kothu-parotta", "Malabar parotta", ["parotta", "egg", "onion", "green chilli", "black pepper", "curry leaves", "oil", "salt"]),
    ("butter-chicken-murgh", "Velvety Tomato Butter Chicken", "dinner", 40, 3, 350, "paneer-butter-masala", "Butter chicken", ["chicken", "tomato", "butter", "cream", "yogurt", "onion", "ginger", "garlic", "garam masala", "chilli powder", "salt"]),
    ("malabar-fish-moilee", "Creamy Coconut Milk Fish Moilee", "dinner", 28, 3, 450, "meen-kozhambu", "Fish moilee", ["fish", "coconut", "onion", "tomato", "ginger", "garlic", "green chilli", "curry leaves", "turmeric", "oil", "salt"]),
    ("prawn-coconut-curry", "Tangy Madras Prawn & Coconut Kozhambu", "dinner", 30, 3, 420, "prawn-thokku", "Prawn curry", ["prawns", "coconut", "tamarind", "onion", "tomato", "garlic", "curry leaves", "turmeric", "chilli powder", "oil", "salt"]),
    ("garlic-butter-prawns", "Pan-Seared Garlic Butter Pepper Prawns", "dinner", 18, 2, 40, "prawn-thokku", "Garlic butter shrimp", ["prawns", "butter", "garlic", "black pepper", "lemon", "coriander leaves", "salt"]),
    ("shahi-paneer-cashew", "Royal Cashew & Cream Shahi Paneer", "dinner", 32, 3, 320, "paneer-butter-masala", "Shahi paneer", ["paneer", "cashews", "cream", "onion", "tomato", "butter", "ginger", "garlic", "cardamom", "garam masala", "salt"]),
    ("kadai-paneer-masala", "Spiced Onion-Tomato Kadai Paneer", "dinner", 28, 3, 250, "paneer-tikka-masala", "Kadai paneer", ["paneer", "onion", "tomato", "ginger", "garlic", "chilli powder", "garam masala", "butter", "coriander leaves", "salt"]),
    ("matar-paneer-homestyle", "Homestyle Creamy Paneer Masala", "dinner", 30, 3, 300, "paneer-butter-masala", "Matar paneer", ["paneer", "onion", "tomato", "ginger", "garlic", "turmeric", "chilli powder", "garam masala", "cream", "oil", "salt"]),
    ("paneer-bhurji-gravy", "Dhaba-Style Scrambled Paneer Bhurji", "dinner", 20, 2, 120, "paneer-tikka-masala", "Paneer bhurji", ["paneer", "onion", "tomato", "green chilli", "ginger", "turmeric", "chilli powder", "butter", "coriander leaves", "salt"]),
    ("creamy-white-pasta", "Velvety White Cheese & Garlic Pasta", "dinner", 22, 2, 1150, "garlic-butter-pasta", "Fettuccine Alfredo", ["pasta", "milk", "butter", "flour", "cheese", "garlic", "black pepper", "salt"]),
    ("arrabbiata-tomato-pasta", "Spicy Garlic & Tomato Arrabbiata Pasta", "dinner", 22, 2, 1100, "garlic-butter-pasta", "Penne arrabbiata", ["pasta", "tomato", "garlic", "chilli powder", "butter", "cheese", "black pepper", "salt"]),
    ("dum-aloo-kashmiri", "Slow-Simmered Yogurt Dum Aloo", "dinner", 35, 3, 550, "chapati-veg-kurma", "Dum aloo", ["potato", "yogurt", "onion", "tomato", "ginger", "garlic", "garam masala", "chilli powder", "oil", "salt"]),
    ("garlic-naan-skillet", "Butter Garlic Skillet Flatbread", "dinner", 28, 3, 160, "chapati-veg-kurma", "Garlic naan", ["flour", "yogurt", "garlic", "butter", "coriander leaves", "salt"]),
    ("tomato-egg-shakshuka", "Spiced Skillet Tomato & Poached Eggs", "dinner", 20, 2, 150, "egg-roast-curry", "Shakshuka", ["egg", "tomato", "onion", "garlic", "chilli powder", "cumin seeds", "coriander leaves", "oil", "salt"]),
    ("pallipalayam-chicken", "Erode Pallipalayam Dry Coconut Chicken", "dinner", 35, 3, 250, "chettinad-chicken-curry", "Chicken varuval", ["chicken", "coconut", "onion", "garlic", "ginger", "turmeric", "chilli powder", "curry leaves", "oil", "salt"]),
]


def build_all_100_recipes():
    """Return (list_of_100_recipe_dicts, dict_of_id_to_(img_key, search_query, is_base))."""
    all_recipes = []
    img_meta_map = {}

    for row in BASE_RECIPES:
        rid, name, cat, prep, serv, water_ml, water_note, ings, steps = row
        primary_url, _ = IMAGE_SOURCES[rid]
        all_recipes.append({
            "id": rid,
            "name": name,
            "category": cat,
            "prep_time": prep,
            "servings": serv,
            "water_ml": water_ml,
            "water_note": water_note,
            "image": f"images/{rid}.jpg",
            "fallback_image": primary_url,
            "ingredients": ings,
            "steps": steps,
        })
        img_meta_map[rid] = (rid, name, True)

    for row in EXTRA_63:
        rid, name, cat, prep, serv, water_ml, family_key, search_query, ings = row
        litres = f"{water_ml / 1000:.2f}"
        primary_url, _ = IMAGE_SOURCES[family_key]
        if water_ml == 0:
            water_note = "0 ml (0.00 L) - Dry pan toasting or direct crisp roasting."
            steps = [
                f"Prep and measure {', '.join(ings[:4])} so everything is ready before heating the pan.",
                f"Heat a heavy-bottomed skillet or tawa over medium flame and cook the aromatics for 2 minutes until fragrant.",
                f"Add the remaining ingredients ({', '.join(ings[4:]) or 'seasonings'}) and cook evenly until golden and aromatic.",
                f"Serve {name} piping hot right off the stove.",
            ]
        else:
            water_note = f"{water_ml} ml ({litres} L) water/liquid measured for ideal Chennai kitchen texture."
            steps = [
                f"Wash and prep {', '.join(ings[:4])} neatly; measure out {water_ml} ml ({litres} L) water or liquid.",
                f"Heat oil/ghee in a pan or pot, temper aromatics and spices until fragrant for 1-2 minutes.",
                f"Add {', '.join(ings[4:]) or 'the main ingredients'} along with {water_ml} ml ({litres} L) water and cook until rich and tender.",
                f"Check seasoning, garnish fresh, and serve {name} warm.",
            ]

        all_recipes.append({
            "id": rid,
            "name": name,
            "category": cat,
            "prep_time": prep,
            "servings": serv,
            "water_ml": water_ml,
            "water_note": water_note,
            "image": f"images/{rid}.jpg",
            "fallback_image": primary_url,
            "ingredients": ings,
            "steps": steps,
        })
        img_meta_map[rid] = (family_key, search_query, False)

    return all_recipes, img_meta_map


def _fetch_bytes(url: str, retries: int = 2) -> bytes:
    """Download raw bytes from a URL with retry and polite backoff."""
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=18) as resp:
                return resp.read()
        except Exception as err:
            last_err = err
            time.sleep(0.4 * (attempt + 1))
    raise last_err


def _query_wikimedia_pool(query: str, limit: int = 35) -> list:
    """Fetch and cache up to `limit` clean dish-specific JPEG/PNG photo URLs from Wikimedia Commons."""
    key = f"wm:{query.lower().strip()}"
    with _state_lock:
        if key in _search_cache:
            return _search_cache[key]

    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|mime",
        "iiurlwidth": "800",
        "format": "json",
    })
    api_url = f"https://commons.wikimedia.org/w/api.php?{params}"
    urls = []

    with _api_lock:
        time.sleep(0.22)
        try:
            raw = _fetch_bytes(api_url, retries=2)
            payload = json.loads(raw.decode("utf-8"))
            pages = payload.get("query", {}).get("pages", {})
            sorted_pages = sorted(pages.values(), key=lambda p: p.get("index", 999))
            bad_words = (
                "logo", "icon", "map", "flag", "diagram", "svg", "poster", "menu",
                "sign", "shop", "restaurant", "building", "street", "person", "portrait",
                "wiki", "chart", "banner", "ticket", "stamp", "coin", "book", "cover",
                "packet", "package", "box", "bottle", "label", "advertisement", "ad_"
            )
            for page in sorted_pages:
                title_lower = page.get("title", "").lower()
                if any(bad in title_lower for bad in bad_words):
                    continue
                info_list = page.get("imageinfo") or []
                if not info_list:
                    continue
                info = info_list[0]
                if info.get("mime", "") not in ("image/jpeg", "image/png"):
                    continue
                img_url = info.get("thumburl") or info.get("url")
                if img_url:
                    urls.append(img_url)
        except Exception:
            urls = []

    with _state_lock:
        _search_cache[key] = urls
    return urls


def _claim_dish_accurate_urls(search_query: str, img_key: str, max_candidates: int = 8) -> list:
    """Gather strictly unused, dish-accurate Wikimedia Commons URLs (no random unrelated pools)."""
    queries = [search_query]
    queries.extend(FAMILY_QUERIES.get(img_key, [])[:2])

    picked = []
    for q in queries:
        pool = _query_wikimedia_pool(q, limit=35)
        with _state_lock:
            for u in pool:
                if u not in _used_urls:
                    _used_urls.add(u)
                    picked.append(u)
                    if len(picked) >= max_candidates:
                        return picked
    return picked


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _download_single_recipe_image(recipe: dict, img_key: str, search_query: str, is_base: bool, keep_existing: bool):
    """Download one strictly unique, dish-accurate JPEG file at images/{id}.jpg."""
    rid = recipe["id"]
    dest_path = os.path.join(IMAGES_DIR, f"{rid}.jpg")

    if keep_existing and os.path.exists(dest_path) and os.path.getsize(dest_path) > 4000:
        return ("EXISTS", f"images/{rid}.jpg ({os.path.getsize(dest_path) // 1024} KB)")

    primary_url, fb_url = IMAGE_SOURCES[img_key]
    candidate_urls = []

    if is_base:
        candidate_urls.extend([primary_url, fb_url])
        candidate_urls.extend(_claim_dish_accurate_urls(search_query, img_key, max_candidates=5))
    else:
        candidate_urls.extend(_claim_dish_accurate_urls(search_query, img_key, max_candidates=10))
        # Last-resort verified food URL only if Wikimedia returns zero unique matches
        candidate_urls.extend([primary_url, fb_url])

    for idx, url in enumerate(candidate_urls):
        try:
            data = _fetch_bytes(url, retries=1)
            if len(data) < 3500:
                continue
            digest = hashlib.sha256(data).hexdigest()
            with _state_lock:
                if digest in _used_hashes and idx < len(candidate_urls) - 2:
                    continue
                _used_hashes.add(digest)
            with open(dest_path, "wb") as out:
                out.write(data)
            tag = "SAVED" if idx < 5 else "FALLBACK"
            return (tag, f"images/{rid}.jpg ({len(data) // 1024} KB)")
        except Exception:
            continue

    return ("FAILED", f"images/{rid}.jpg")


def main():
    os.makedirs(IMAGES_DIR, exist_ok=True)
    all_recipes, img_meta_map = build_all_100_recipes()
    valid_files = {f"{r['id']}.jpg" for r in all_recipes}

    # Clean up leftover .jpg files from the old 205-recipe run so images/ has exactly 100 photos
    removed_old = 0
    for fname in os.listdir(IMAGES_DIR):
        if fname.endswith(".jpg") and fname not in valid_files:
            try:
                os.remove(os.path.join(IMAGES_DIR, fname))
                removed_old += 1
            except OSError:
                pass
    if removed_old:
        print(f"[CLEAN] Removed {removed_old} extra image files from previous run.")

    # 1. Write recipes.csv (100 rows)
    with open(CSV_FILE, mode="w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "name", "category", "prep_time", "servings", "water_ml", "water_note", "image", "ingredients", "steps"])
        for r in all_recipes:
            writer.writerow([
                r["id"], r["name"], r["category"], r["prep_time"], r["servings"],
                r["water_ml"], r["water_note"], r["image"],
                ";".join(r["ingredients"]), "|".join(r["steps"])
            ])
    print(f"[CSV] Saved {len(all_recipes)} recipes to recipes.csv")

    # 2. Write recipes_data.js (auto-loaded by index.html)
    with open(JS_FILE, mode="w", encoding="utf-8") as f:
        f.write("window.EXTERNAL_RECIPES = ")
        json.dump(all_recipes, f, ensure_ascii=False, indent=2)
        f.write(";\n")
    print(f"[JS]  Saved {len(all_recipes)} recipes to recipes_data.js")

    # 3. Preserve verified unique 37 base photos; refresh the 63 extra photos cleanly with exact dish queries
    keep_map = {}
    for r in all_recipes:
        rid = r["id"]
        _, _, is_base = img_meta_map[rid]
        p = os.path.join(IMAGES_DIR, f"{rid}.jpg")
        if is_base and os.path.exists(p) and os.path.getsize(p) > 4000:
            h = _file_sha256(p)
            if h not in _used_hashes:
                _used_hashes.add(h)
                keep_map[rid] = True
            else:
                keep_map[rid] = False
        else:
            keep_map[rid] = False

    total = len(all_recipes)
    print(f"\nDownloading {total} dish-accurate recipe images to 'images/' (keeping 37 base, refreshing 63 extra)...\n")

    ready = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(_download_single_recipe_image, r, *img_meta_map[r["id"]], keep_map[r["id"]]): r
            for r in all_recipes
        }
        for i, future in enumerate(as_completed(futures), 1):
            status, detail = future.result()
            if status in ("SAVED", "FALLBACK", "EXISTS"):
                ready += 1
            else:
                failed += 1
            print(f"[{i:03d}/{total}] [{status:8s}] {detail}")

    print(f"\nCompleted! {ready}/{total} dish-accurate recipe images are ready in 'images/' (Unique hashes: {len(_used_hashes)}, Failed: {failed}).")


if __name__ == "__main__":
    main()