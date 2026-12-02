# tvbox-py

Wilson 自用 TVBox py 插件订阅，给 Yingxia 用。

## 在 Yingxia 里订阅

订阅地址（在 Yingxia 里添加订阅时填这个）：

```
https://raw.githubusercontent.com/meng19871219/tvbox-py/main/cat.json
```

## 现在有的源

| 源 | 文件 |
| --- | --- |
| Marc Dorcel | `py/xmovix_marc_dorcel.py` |
| 欧美中字 | `py/hdys_oumeizhongzi.py` |
| UU | `py/UU_modified.py` |
| ONE一个 | `py/one_modified.py` |
| 含羞草 | `py/upload_modified.py` |
| 月色视频 | `py/upload-d252638d_modified.py` |
| 含羞草2 | `py/upload-4313b8fb_modified.py` |

## 加新源

1. 把新的 `.py` 文件放进 `py/`。
2. 在 `cat.json` 的 `sites` 里加一条，`type` 是 `3`，`api` 写 `./py/文件名.py`。
3. 提交后 Yingxia 里刷新订阅就能看到。
