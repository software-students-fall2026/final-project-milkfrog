import os
import uuid

import pytest

from pymongo import MongoClient


@pytest.fixture
def db():

    client=MongoClient(os.getenv("MONGO_URI","mongodb://localhost:27017"))

    name="test"+uuid.uuid4().hex

    yield client[name]
    
    client.drop_database(name)
