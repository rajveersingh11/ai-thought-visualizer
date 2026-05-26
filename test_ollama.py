import httpx
import asyncio
import time

async def test():
    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            # Wait for Ollama to be ready
            for i in range(10):
                try:
                    r = await client.get('http://ollama:11434')
                    if r.status_code < 500:
                        print(f"Ollama ready on attempt {i+1}")
                        break
                except:
                    print(f"Attempt {i+1}: waiting...")
                    await asyncio.sleep(1)
            
            # Now test tags
            r = await client.get('http://ollama:11434/api/tags')
            print("Tags status:", r.status_code)
            models = r.json().get('models', [])
            print(f"Models found: {len(models)}")
            for m in models:
                print(f"  - {m['name']}")
            
            if models:
                # Test chat with first model
                model_name = models[0]['name']
                payload = {
                    "model": model_name,
                    "messages": [{"role": "user", "content": "hello"}],
                    "stream": False
                }
                r2 = await client.post('http://ollama:11434/api/chat', json=payload, timeout=30)
                print(f"\nChat with {model_name}: {r2.status_code}")
                if r2.status_code == 200:
                    resp = r2.json()
                    print(f"Response: {resp.get('message', {}).get('content', '')[:100]}")
        except Exception as e:
            print("Error:", e)

asyncio.run(test())
