import asyncio
from bootstrap import bootstrap_platform, shutdown_platform

async def main():
    platform = await bootstrap_platform(connect_db=True)
    try:
        print(platform.db_available, platform.city.snapshot())
    finally:
        await shutdown_platform(platform)

if __name__ == '__main__':
    asyncio.run(main())
