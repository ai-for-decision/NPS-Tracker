from concurrent.futures import ThreadPoolExecutor

from nps import db as dbmod


def test_get_db_is_safe_under_concurrent_first_use(tmp_path):
    url = f"sqlite:///{tmp_path / 'c.db'}"
    with ThreadPoolExecutor(8) as ex:
        dbs = list(ex.map(lambda _: dbmod.get_db(url), range(16)))
    assert len({id(d) for d in dbs}) == 1
