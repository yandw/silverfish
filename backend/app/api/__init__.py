"""
API路由模块
"""

from flask import Blueprint

silverfish_bp = Blueprint('silverfish', __name__)

from . import silverfish  # noqa: E402, F401
