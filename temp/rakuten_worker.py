from workers import WorkerEntrypoint, Response
import re
import unicodedata
from collections import Counter
import json
import urllib.parse
import js  # JavaScript FFI

class RakutenAnalysisWorker(WorkerEntrypoint):
    """楽天商品搜索与词频分析 Worker"""
    
    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7,ja;q=0.6',
            'Accept-Encoding': 'gzip, deflate, br',
            'Referer': 'https://search.rakuten.co.jp/',
        }

    async def fetch(self, request, env):
        """主要的请求处理函数"""
        url = js.URL.new(request.url)
        
        # 解析路径和查询参数
        if url.pathname == "/":
            return self._api_docs()
        elif url.pathname == "/search":
            return await self._handle_search(request)
        elif url.pathname == "/analyze":
            return await self._handle_analysis(request)
        elif url.pathname == "/health":
            return Response("OK", status=200)
        else:
            return Response("Not Found", status=404)

    def _api_docs(self):
        """API 文档"""
        docs = {
            "name": "楽天商品搜索与词频分析API",
            "version": "1.0.0",
            "endpoints": {
                "/search": {
                    "method": "POST",
                    "description": "搜索楽天商品",
                    "parameters": {
                        "keywords": "搜索关键词列表",
                        "max_pages": "最大页数 (默认1)",
                        "analyze_text": "是否进行词频分析 (默认true)"
                    }
                },
                "/analyze": {
                    "method": "POST", 
                    "description": "对文本进行词频分析",
                    "parameters": {
                        "text": "要分析的文本"
                    }
                },
                "/health": {
                    "method": "GET",
                    "description": "健康检查"
                }
            }
        }
        return Response(json.dumps(docs, ensure_ascii=False, indent=2), 
                       headers={'Content-Type': 'application/json; charset=utf-8'})

    async def _handle_search(self, request):
        """处理搜索请求"""
        try:
            body = await request.json()
            keywords = body.get('keywords', [])
            max_pages = body.get('max_pages', 1)
            analyze_text = body.get('analyze_text', True)
            
            if not keywords:
                return Response(
                    json.dumps({"error": "Keywords are required"}, ensure_ascii=False),
                    status=400,
                    headers={'Content-Type': 'application/json; charset=utf-8'}
                )
            
            results = []
            all_text = ""
            
            for keyword in keywords:
                print(f"搜索关键词: {keyword}")
                items = await self._search_keyword(keyword.strip(), max_pages)
                results.extend(items)
                
                # 收集文本用于分析
                if analyze_text:
                    for item in items:
                        all_text += " " + item.get('title', '') + " " + item.get('description', '')
            
            response_data = {
                "total_products": len(results),
                "keywords": keywords,
                "products": results
            }
            
            # 如果启用词频分析
            if analyze_text and all_text.strip():
                analysis = self._analyze_text(all_text)
                response_data["text_analysis"] = analysis
            
            return Response(
                json.dumps(response_data, ensure_ascii=False, indent=2),
                headers={'Content-Type': 'application/json; charset=utf-8'}
            )
            
        except Exception as e:
            return Response(
                json.dumps({"error": str(e)}, ensure_ascii=False),
                status=500,
                headers={'Content-Type': 'application/json; charset=utf-8'}
            )

    async def _handle_analysis(self, request):
        """处理纯文本分析请求"""
        try:
            body = await request.json()
            text = body.get('text', '')
            
            if not text:
                return Response(
                    json.dumps({"error": "Text is required"}, ensure_ascii=False),
                    status=400,
                    headers={'Content-Type': 'application/json; charset=utf-8'}
                )
            
            analysis = self._analyze_text(text)
            
            return Response(
                json.dumps(analysis, ensure_ascii=False, indent=2),
                headers={'Content-Type': 'application/json; charset=utf-8'}
            )
            
        except Exception as e:
            return Response(
                json.dumps({"error": str(e)}, ensure_ascii=False),
                status=500,
                headers={'Content-Type': 'application/json; charset=utf-8'}
            )

    async def _search_keyword(self, keyword, max_pages=1):
        """搜索单个关键词"""
        items = []
        
        for page in range(1, max_pages + 1):
            try:
                url = self._build_search_url(keyword, page)
                print(f"请求URL: {url}")
                
                # 使用 Workers 的 fetch API
                response = await js.fetch(url, {
                    'headers': self.headers,
                    'method': 'GET'
                })
                
                if not response.ok:
                    print(f"请求失败: {response.status}")
                    break
                
                html = await response.text()
                page_items = self._extract_items_from_html(html, keyword)
                items.extend(page_items)
                
                print(f"第{page}页找到 {len(page_items)} 个商品")
                
            except Exception as e:
                print(f"获取第{page}页时出错: {e}")
                break
        
        return items

    def _build_search_url(self, keyword, page=1):
        """构建搜索URL"""
        encoded_keyword = urllib.parse.quote(keyword)
        if page == 1:
            return f"https://search.rakuten.co.jp/search/mall/{encoded_keyword}/"
        else:
            return f"https://search.rakuten.co.jp/search/mall/{encoded_keyword}/?p={page}"

    def _extract_items_from_html(self, html, keyword):
        """从HTML中提取商品信息"""
        items = []
        
        # 使用 JavaScript 的 DOMParser
        parser = js.DOMParser.new()
        doc = parser.parseFromString(html, 'text/html')
        
        # 楽天商品链接选择器
        selectors = [
            'a.dui-item.searchresultitem.title-control-wrapper--3XZX9',
            'a[data-track-type="item"][data-track-card="search"]',
            'a.dui-item.searchresultitem',
            'a[data-track-type="item"]',
            'a[href*="item.rakuten.co.jp"]'
        ]
        
        elements = []
        for selector in selectors:
            found_elements = doc.querySelectorAll(selector)
            if found_elements.length > 0:
                elements = list(found_elements)
                break
        
        for element in elements:
            try:
                # 提取商品信息
                item = self._extract_item_info(element, keyword)
                if item:
                    items.append(item)
            except Exception as e:
                print(f"提取商品信息时出错: {e}")
                continue
        
        return items

    def _extract_item_info(self, element, keyword):
        """提取单个商品信息"""
        try:
            # 提取标题
            title = ""
            title_selectors = [
                'h2.title-wrapper--2ELwz',
                '.title-wrapper--2ELwz', 
                'h2[class*="title"]',
                '.title'
            ]
            
            for selector in title_selectors:
                title_elem = element.querySelector(selector)
                if title_elem:
                    title = title_elem.textContent.strip()
                    break
            
            # 如果没有找到标题，尝试从 alt 属性获取
            if not title:
                img_elem = element.querySelector('img')
                if img_elem and img_elem.alt:
                    title = img_elem.alt.strip()
            
            # 提取图片URL
            image_url = ""
            img_elem = element.querySelector('img')
            if img_elem:
                image_url = img_elem.src or img_elem.getAttribute('data-src') or ""
            
            # 提取商品链接
            product_url = element.href or ""
            if product_url and not product_url.startswith('http'):
                if product_url.startswith('/'):
                    product_url = 'https://item.rakuten.co.jp' + product_url
                else:
                    product_url = 'https://item.rakuten.co.jp/' + product_url
            
            # 提取价格
            price = element.getAttribute('data-track-price') or ""
            if not price:
                price_selectors = ['.price', '[class*="price"]', '.priceValue']
                for selector in price_selectors:
                    price_elem = element.querySelector(selector)
                    if price_elem:
                        price_text = price_elem.textContent.strip()
                        # 提取数字
                        price_match = re.search(r'[\d,]+', price_text.replace('¥', '').replace('円', ''))
                        if price_match:
                            price = price_match.group().replace(',', '')
                        break
            
            # 提取其他属性
            item_id = element.getAttribute('data-id') or element.getAttribute('data-track-itemid') or ""
            shop_id = element.getAttribute('data-shop-id') or ""
            
            # 只有标题或图片存在时才添加商品
            if title or image_url:
                return {
                    'keyword': keyword,
                    'title': title or "无标题",
                    'image_url': image_url,
                    'product_url': product_url,
                    'price': price,
                    'item_id': item_id,
                    'shop_id': shop_id,
                    'description': title  # 用于文本分析
                }
            
            return None
            
        except Exception as e:
            print(f"提取商品详情时出错: {e}")
            return None

    def _analyze_text(self, text):
        """文本词频分析"""
        try:
            # 1. Unicode 规范化
            text_nfkc = unicodedata.normalize("NFKC", text)
            
            # 2. 清理文本 - 移除[PR]标签和装饰符号
            text_nfkc = re.sub(r"\[PR\]", " ", text_nfkc)
            text_nfkc = re.sub(r"[\/・／｜|]", " ", text_nfkc)
            text_nfkc = re.sub(r"【[^】]*】", " ", text_nfkc)
            text_nfkc = re.sub(r"\(?0\d{1,4}\-?\d{2,4}\-?\d{3,4}\)?", " ", text_nfkc)
            
            # 替换各种标点符号为空格
            punct_pattern = r"[\,\.\!\?\:\;\(\)\[\]\{\}\<\>～〜\-\—\^\*\+\=\"\"\'\–\—\_◆■★…　]"
            text_nfkc = re.sub(punct_pattern, " ", text_nfkc)
            
            # 3. 按空白符分词
            tokens = [t for t in re.split(r"\s+", text_nfkc) if t]
            
            # 4. 清理每个词条
            def clean_token(tok):
                tok = tok.strip()
                tok = re.sub(r"^[\.\,\!\?\:\;]+|[\.\,\!\?\:\;]+$", "", tok)
                return tok
            
            tokens = [clean_token(t) for t in tokens]
            
            # 5. 过滤无意义的词条
            def is_meaningful(tok):
                if not tok:
                    return False
                if tok.upper() == "PR":
                    return False
                if re.fullmatch(r"[A-Za-z0-9]", tok):
                    return False
                if re.fullmatch(r"[\-\=\+\&\@\#\$\%\~]+", tok):
                    return False
                return True
            
            tokens = [t for t in tokens if is_meaningful(t)]
            
            # 6. 计算词频
            unigram_counts = Counter(tokens)
            total_tokens = sum(unigram_counts.values())
            
            # 构建词频结果
            unigrams = []
            for token, count in unigram_counts.most_common(100):  # 取前100个
                unigrams.append({
                    "token": token,
                    "count": count,
                    "frequency": round(count / total_tokens, 4)
                })
            
            # 7. 计算二元词组
            bigrams = list(zip(tokens, tokens[1:]))
            bigram_counts = Counter(bigrams)
            
            bigram_results = []
            for (token1, token2), count in bigram_counts.most_common(50):  # 取前50个
                bigram_results.append({
                    "bigram": f"{token1} {token2}",
                    "count": count
                })
            
            return {
                "summary": {
                    "total_tokens": total_tokens,
                    "unique_tokens": len(unigram_counts),
                    "analyzed_text_length": len(text)
                },
                "unigrams": unigrams,
                "bigrams": bigram_results
            }
            
        except Exception as e:
            print(f"文本分析时出错: {e}")
            return {
                "error": f"文本分析失败: {str(e)}",
                "summary": {
                    "total_tokens": 0,
                    "unique_tokens": 0,
                    "analyzed_text_length": len(text) if text else 0
                },
                "unigrams": [],
                "bigrams": []
            }

# Worker 入口点
default = RakutenAnalysisWorker()