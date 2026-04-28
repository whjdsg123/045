import jieba
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from app.models import Item, Match, Notification, db
from flask import current_app
from datetime import datetime

class SimilarityMatcher:
    def __init__(self):
        self.stop_words = set([
            '的', '了', '是', '在', '我', '有', '和', '就',
            '不', '人', '都', '一', '一个', '上', '也', '很',
            '到', '说', '要', '去', '你', '会', '着', '没有',
            '看', '好', '自己', '这', '那', '他', '她', '它',
            '啊', '吧', '呢', '吗', '呀', '哦', '嗯', '哈'
        ])
    
    def preprocess_text(self, text):
        if not text:
            return ''
        text = re.sub(r'[^\u4e00-\u9fa5a-zA-Z0-9\s]', '', text)
        words = jieba.cut(text)
        filtered_words = [w for w in words if w not in self.stop_words and w.strip()]
        return ' '.join(filtered_words)
    
    def build_item_features(self, item):
        features = []
        if item.title:
            features.append(item.title)
        if item.description:
            features.append(item.description)
        if item.item_type:
            features.append(item.item_type)
        if item.color:
            features.append(item.color)
        if item.brand:
            features.append(item.brand)
        if item.location:
            features.append(item.location)
        return ' '.join(features)
    
    def calculate_similarity(self, item1, item2):
        text1 = self.preprocess_text(self.build_item_features(item1))
        text2 = self.preprocess_text(self.build_item_features(item2))
        
        if not text1.strip() or not text2.strip():
            return 0.0
        
        if item1.item_type != item2.item_type:
            return 0.0
        
        vectorizer = TfidfVectorizer()
        try:
            tfidf_matrix = vectorizer.fit_transform([text1, text2])
            similarity = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0]
            
            if item1.color and item2.color:
                color_sim = 1.0 if item1.color == item2.color else 0.3
                similarity = similarity * 0.7 + color_sim * 0.3
            
            return float(similarity)
        except:
            return 0.0
    
    def find_matches_for_item(self, new_item):
        threshold = current_app.config.get('SIMILARITY_THRESHOLD', 0.6)
        matches = []
        
        if new_item.item_category == 'lost':
            candidates = Item.query.filter_by(
                item_category='found',
                status='active'
            ).all()
        else:
            candidates = Item.query.filter_by(
                item_category='lost',
                status='active'
            ).all()
        
        for candidate in candidates:
            if candidate.id == new_item.id:
                continue
            
            existing_match = Match.query.filter(
                ((Match.item_id == new_item.id) & (Match.matched_item_id == candidate.id)) |
                ((Match.item_id == candidate.id) & (Match.matched_item_id == new_item.id))
            ).first()
            
            if existing_match:
                continue
            
            score = self.calculate_similarity(new_item, candidate)
            
            if score >= threshold:
                match = Match(
                    item_id=new_item.id,
                    matched_item_id=candidate.id,
                    similarity_score=score
                )
                matches.append(match)
                
                self._create_notifications(new_item, candidate, score)
        
        return matches
    
    def _create_notifications(self, item1, item2, score):
        message1 = f"发现可能匹配的物品！您发布的\"{item1.title}\"与\"{item2.title}\"的匹配度为{int(score*100)}%。"
        message2 = f"发现可能匹配的物品！您发布的\"{item2.title}\"与\"{item1.title}\"的匹配度为{int(score*100)}%。"
        
        notification1 = Notification(
            user_id=item1.user_id,
            message=message1,
            item_id=item2.id
        )
        
        notification2 = Notification(
            user_id=item2.user_id,
            message=message2,
            item_id=item1.id
        )
        
        db.session.add(notification1)
        db.session.add(notification2)
