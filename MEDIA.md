# 素材说明

## 仓库内的演示

[双峰示例](examples/preview.gif)展示独立标志层与场景合成的关系。标志、山景和桥景均由[示例代码](examples/demo.py)绘制。预览取自该程序生成的左右对照片，时长 6 秒，无声。示例代码、原创图形和动图及[双屏导演台截图](examples/director.webp)随项目采用 [MIT 许可证](LICENSE)。

## 参考视频

两支 MP4 原片放在 [GitHub Releases](https://github.com/KongsenAlan/logo-match-cut/releases/tag/reference-videos)，与安装包分开提供。

- [重庆交通大学《行远》最终版](https://github.com/KongsenAlan/logo-match-cut/releases/download/reference-videos/xingyuan-final.mp4) · 高清四版，1920 × 1080，30 fps，共 1,454 帧。首帧为公路转角，第 05 镜是沿左轨向上行驶的和谐号。
- [奔驰《Nature or Nothing》](https://github.com/KongsenAlan/logo-match-cut/releases/download/reference-videos/mercedes-benz-reference.mp4) · 1280 × 720，24 fps。用于研究白线、自然纹理与品牌标志之间的衔接。片尾署名 Mercedes-EQ。

两支视频仅供观摩。项目的 MIT 许可证不涵盖这些视频及其中的摄影、配乐、校徽和品牌标志。相关权利归各自权利人，下载不代表获得剪辑、再发布或商业使用授权。

## 《行远》案例

[逐镜复盘](references/行远逐镜复盘.md)介绍制作时的构图选择、反馈和修订方法。[时间轴](references/时间轴-行远.json)记录画幅、帧率、镜头边界、封面与回闪的取帧关系。它们可用于学习和安排新片节奏，无法单独还原学校成片。

本项目未单独提供校徽原稿、底片、音轨、抖音节奏参考片或分层工程。提到的学校、品牌与产品用于说明案例。

## 丰田品牌概念片

README 里的桥拱、伞翼和热气球来自独立概念片的试剪经验。仓库只介绍方法，不包含该片、品牌标志、车辆影像或试剪素材。双屏截图使用双峰示例中的原创画面。

## 制作自己的短片

为每个镜头保留素材来源、作者、使用范围和修改方式，在 `shots.csv` 的 `source`、`rights`、`note` 中记录。配乐单独记入 `timeline.json` 的 `music_source` 和 `music_rights`。区分实拍、补绘、生成画面与三维示意。对外分享工程时一并检查底片、透明帧序列、含缩略图的选材页和试叠页。

导演台供本地审片。即使只选一镜，生成的目录也可能包含完整配乐、逐帧画面、文件名、来源和备注。导出的取舍 JSON 还包含未入选方案的调整记录。分享前请逐项核对内容和使用范围。
