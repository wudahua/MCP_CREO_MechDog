# FEAT-281锛氬厜瀛︽潗璐ㄩ璁俱€丣PEG 鏄剧ず妯″紡涓?PS5 DualSense V5.1 璐撮潰绮句慨

绫诲瀷锛氬姛鑳?
浼樺厛绾э細P2

鐘舵€侊細寰呭悎鍏ュ彂鐗?
鐩爣鐗堟湰锛?.143.0

鏉ユ簮涓庡叧鑱旓細鎵挎帴 [FEAT-275](FEAT-275_PS5_PRODUCT_APPEARANCE_V4.md)锛圴4 23 浠惰閰嶏級锛涘弬鑰?[PS5 DualSense Benchmark 鍙傝€僝(../../examples/ps5_dualsense/README.md) 涓?[鍔熻兘鑳藉姏鍦板浘](../CAPABILITY_MATRIX.md)銆?
鍒嗙被渚濇嵁锛歏4 娓叉煋瑙傛劅浠嶅亸鈥滃伐绋嬬伆妯♀€濓紝涓旀闈㈡寜閿笌鍗佸瓧閿瓨鍦ㄦ诞绌?閿欎綅锛涢渶瑕?MCP 鎻愪緵鍝戝厜/閽㈢惔榛?鍗婇€?鍙戝厜绛夋潗璐ㄤ笌鏃犳潅杈瑰弽灏勬覆鏌擄紝骞舵寜澹充綋鏇查潰瀹炴祴楂樺害閲嶅仛璐撮潰鎸夐敭銆?
## 闂鎴栫洰鏍?
1. `creo_recolor_assembly` / `recolor_part` 鍙兘鍐?RGB锛屽厜瀛﹀弬鏁板浐瀹氾紱JPEG 瀵煎嚭鏃犳硶鍒囨崲鏄剧ず妯″紡銆?2. V4 鍗佸瓧閿笌鍔ㄤ綔閿寜鍏ㄥ眬甯告暟 Z 寤烘ā锛屽渚ч敭甯介珮浜庡眬閮ㄦ洸闈㈡暟姣背锛孋reate/Options 鏃犳矇瀛斻€?
## 鑼冨洿涓庝氦浠?
- [x] **鏉愯川棰勮**锛歚recolor_assembly` 鏂板鍙€?`materials`锛堝鏃?鈫?棰勮鍚嶆垨鍏夊瀛楀吀锛夛紝`recolor_part` 璧嬪€兼柊澧炲彲閫?`material`锛涢璁?`default/matte/satin/gloss/piano_black/translucent/emissive/metallic`锛屽彲瑕嗗啓 `ambient/diffuse/highlite/shininess/transparency/reflection/highlight_color`锛涘師鐢熷啓鍏?`ProSurfaceAppearanceProps`锛屽洖璇绘柊澧?`optical`銆?- [x] **鏄剧ず妯″紡**锛歚jpeg_options.display_style`锛坄default/shaded/shaded_with_edges/shaded_with_reflection`锛夛紝鍘熺敓 RAII 涓存椂鍒囨崲浼氳瘽 `display` 骞跺湪鎴浘鍚庢仮澶嶏紝鍥炴墽缁欏嚭 `display_style_applied` 涓庤缃?鎭㈠杩斿洖鐮併€?- [x] **PS5 V5.1**锛歔v5_parts.py](../../examples/ps5_dualsense/v5_parts.py) 鎸夋斁鏍锋洸闈㈣В鏋愰珮搴﹁〃閲嶅仛 10 鏋氭闈㈤敭锛? 鍔ㄤ綔閿€? 鍒嗕綋绠ご鍗佸瓧閿€丆reate/Options锛夛紝閿簳娣辨彃娌夊瓟锛岄《闈㈤珮鍑哄眬閮ㄦ洸闈?1.2鈥?.6 mm銆?
## 楠屾敹鏍囧噯

| 鐜 / 鐢ㄤ緥 | 鍛戒护鎴栨搷浣?| 鍙垽鏂殑棰勬湡缁撴灉 |
| --- | --- | --- |
| Windows / Python | `tests/unit/test_feat281_material_finish_and_preview.py`銆乣tools/dev_check.py` | 10 椤瑰崟娴嬮€氳繃銆侀鏍?0 鍛婅銆?3 浠惰鍒掗浂纭紪鐮佹嫇鎵?ID |
| 鏈満 Creo 10 | 鏉愯川 + 涓夌 `display_style` 鍐掔儫锛?3 浠舵€昏 | RGB 鍥炶璇樊 0.0锛涗笁妯″紡 `set_code=0, restore_code=0`锛沗ProFit` 骞叉秹 0 瀵?|

## 瀹炵幇涓庤瘉鎹?
- 2026-12-31 Creo 10.0.0.0锛氭潗璐ㄥ啋鐑?recolor 浣滀笟 `4e75f4d85b7343c681b1141be65d66ba`锛沗shaded`/`shaded_with_reflection`/`shaded_with_edges` 棰勮浣滀笟 `f98d5a31`/`af158214`/`07b702b1` 鍧?`applied=true`銆?- V5.1 鎬昏 `ps5_v51_asm`锛氳閰?`f7550999906044ab8a1d3baaf8c3655a`锛屾潗璐?`a4f08220e3c742648aca601a8ac95b2e`锛宍pro_fit_exact` 骞叉秹 0 瀵癸紙0.0 mm鲁锛夛紝STEP 895,993 B銆?- 鍚?C++ 鍘熺敓鍙樻洿锛坄appearance.h`銆乣preview.h`銆乣generic_dispatch.cpp`锛夛紝鍗囩骇鍚庨』閲嶇紪 `creo_worker.exe`锛屾棤闇€閲嶇紪甯搁┗鍥炶皟 DLL銆?- 鏈祴锛欳reo 9 / 12.4锛沗gloss`/`metallic` 棰勮鏈崟鐙疄鏈哄嚭鍥俱€?