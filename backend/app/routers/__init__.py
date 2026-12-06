"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

注意注册顺序：移库工作流路由含 ``/api/transfer/warehouses`` 这类两段式固定路径，
必须排在通用资源路由 ``/api/{module}/{entry_id}`` 之前，否则会被动态路径抢先
匹配并因 ``entry_id`` 非整数返回 422。
"""
from app.routers import cross_module, resource, transfer

ROUTERS = [cross_module, transfer, resource]
