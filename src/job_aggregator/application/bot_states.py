from aiogram.fsm.state import State, StatesGroup


class ProfileSetup(StatesGroup):
    role = State()
    experience = State()
    remote = State()
    locations = State()
    skills = State()


class SearchSetup(StatesGroup):
    query = State()


class AlertSetup(StatesGroup):
    query = State()
