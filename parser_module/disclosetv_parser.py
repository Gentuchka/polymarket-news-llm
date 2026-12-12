import requests
from bs4 import BeautifulSoup
import json
from datetime import datetime

def parse_with_requests():
    url = "https://www.disclose.tv"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    
    try:
        # Загрузка страницы
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()  # Проверка на ошибки HTTP
        
        # Парсинг HTML
        soup = BeautifulSoup(response.text, 'html.parser')
        articles = soup.find_all('article', class_='article')
        
        results = []
        
        for article in articles:
            # Извлечение данных
            article_data = {
                'title': None,
                'url': None,
                'image': None,
                'category': None,
                'is_new': False,
                'timestamp': datetime.utcnow().isoformat()
            }
            
            # Заголовок и ссылка
            title_tag = article.find('h3', class_='title')
            if title_tag and title_tag.a:
                article_data['title'] = title_tag.a.text.strip()
                article_data['url'] = title_tag.a['href']
            
            # Изображение
            img_tag = article.find('img')
            if img_tag:
                # Используем data-src если доступен (lazy loading)
                article_data['image'] = img_tag.get('data-src') or img_tag.get('src')
            
            # Категория
            category_tag = article.find('span', class_='kicker-text')
            if category_tag:
                article_data['category'] = category_tag.text.strip()
            
            # Метка "NEW"
            new_tag = article.find('div', class_='corner-new')
            if new_tag:
                article_data['is_new'] = True
            
            results.append(article_data)
        
        return results
    
    except requests.exceptions.RequestException as e:
        print(f"Ошибка при запросе: {e}")
        return []
    except Exception as e:
        print(f"Ошибка при парсинге: {e}")
        return []

def parse_with_selenium(): # Если понадобится, добавим
    pass


if __name__ == "__main__":
    # Парсинг и вывод результатов
    articles = parse_with_requests()
    
    print(f"Найдено статей: {len(articles)}")
    print(json.dumps(articles, indent=2, ensure_ascii=False))